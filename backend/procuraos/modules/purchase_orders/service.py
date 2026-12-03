"""Purchase order creation, issuance and goods receipt."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core.errors import Conflict, ValidationFailed, VersionMismatch
from ...core.money import Money
from ...core.permissions import Actor, Perm
from ...core.state_machines import (
    PO_TRANSITIONS,
    REQUEST_TRANSITIONS,
    PurchaseOrderStatus,
    RequestStatus,
    RFQStatus,
    transition,
)
from ...db.scoping import get_scoped
from ..audit import service as audit
from ..comparison.models import AwardDecision
from ..quotations.models import Quote
from ..requisitions.models import PurchaseRequest
from ..sourcing.models import RFQ
from ..suppliers.models import Supplier
from .models import GoodsReceipt, GoodsReceiptLine, PurchaseOrder, PurchaseOrderLine

COST_TO_SHIPPING = {"FREIGHT", "INSURANCE", "DUTY", "HANDLING"}


def create_purchase_order(
    session: Session, *, actor: Actor, award_id: uuid.UUID
) -> PurchaseOrder:
    """Create a PO from an *approved* award, freezing commercial terms."""
    actor.require(Perm.PO_CREATE)
    award = get_scoped(session, AwardDecision, award_id, actor.organization_id, label="award")
    if award.decision != "APPROVED":
        raise Conflict(
            f"purchase order requires an approved award; award is {award.decision}"
        )

    existing = session.scalar(
        select(PurchaseOrder).where(
            PurchaseOrder.organization_id == actor.organization_id,
            PurchaseOrder.award_decision_id == award.id,
        )
    )
    if existing is not None:
        raise Conflict(
            f"a purchase order already exists for this award ({existing.po_number})"
        )

    quote = session.get(Quote, award.quote_id)
    if quote is None:
        raise ValidationFailed("award references a missing quote")
    supplier = session.get(Supplier, award.supplier_id)
    if supplier is None:
        raise ValidationFailed("award references a missing supplier")
    rfq = session.get(RFQ, quote.rfq_id)

    subtotal = Money.zero(quote.currency)
    tax_total = Money.zero(quote.currency)
    for line in quote.lines:
        extended = Money(line.line_total, quote.currency)
        subtotal = subtotal + extended
        if line.tax_percent is not None:
            tax_total = tax_total + Money(
                extended.amount * line.tax_percent / Decimal(100), quote.currency
            )

    shipping = Money.zero(quote.currency)
    for cost in quote.costs:
        if cost.cost_type.value in COST_TO_SHIPPING:
            shipping = shipping + Money(cost.amount, quote.currency)

    grand = subtotal + tax_total + shipping

    po = PurchaseOrder(
        organization_id=actor.organization_id,
        supplier_id=supplier.id,
        award_decision_id=award.id,
        quote_id=quote.id,
        currency=quote.currency,
        subtotal=subtotal.amount,
        tax_total=tax_total.amount,
        shipping_total=shipping.amount,
        grand_total=grand.amount,
        delivery_terms=quote.incoterm,
        payment_terms=quote.payment_terms,
        expected_delivery=None,
        terms_snapshot={
            "quote_id": str(quote.id),
            "quote_version": quote.version,
            "supplier": supplier.legal_name,
            "payment_terms": quote.payment_terms,
            "currency": quote.currency,
            "lines": [
                {
                    "position": line.position,
                    "description": line.description,
                    "quantity": str(line.quantity),
                    "unit": line.unit,
                    "unit_price": str(line.unit_price),
                    "tax_percent": str(line.tax_percent) if line.tax_percent is not None else None,
                    "line_total": str(line.line_total),
                }
                for line in quote.lines
            ],
        },
        status=PurchaseOrderStatus.APPROVED,
        approved_at=datetime.now(UTC),
    )
    session.add(po)
    session.flush()

    for line in quote.lines:
        session.add(
            PurchaseOrderLine(
                organization_id=actor.organization_id,
                purchase_order_id=po.id,
                position=line.position,
                description=line.description,
                unit=line.unit,
                quantity_ordered=line.quantity,
                unit_price=line.unit_price,
                tax_percent=line.tax_percent,
                line_total=line.line_total,
            )
        )

    if rfq is None:
        raise ValidationFailed("the awarded quote does not reference an RFQ")
    if rfq.status is not RFQStatus.AWARDED:
        raise Conflict(
            f"purchase order requires an awarded RFQ; RFQ is {rfq.status.value}"
        )

    request = session.get(PurchaseRequest, rfq.request_id)
    if request is not None and request.status is RequestStatus.SOURCING:
        transition(
            REQUEST_TRANSITIONS, request.status, RequestStatus.ORDERED,
            object_label="request",
        )
        request.status = RequestStatus.ORDERED
        request.version += 1

    session.flush()

    audit.record(
        session,
        actor=actor,
        action="purchase_order.created",
        object_type="PurchaseOrder",
        object_id=po.id,
        organization_id=actor.organization_id,
        after={
            "po_number": po.po_number,
            "award_id": str(award.id),
            "quote_version": quote.version,
            "grand_total": str(po.grand_total),
            "currency": po.currency,
        },
    )
    return po


def issue_purchase_order(
    session: Session, *, actor: Actor, po_id: uuid.UUID
) -> PurchaseOrder:
    actor.require(Perm.PO_CREATE)
    po = get_scoped(session, PurchaseOrder, po_id, actor.organization_id, label="purchase order")
    if po.status is PurchaseOrderStatus.DRAFT:
        transition(PO_TRANSITIONS, po.status, PurchaseOrderStatus.PENDING_APPROVAL, object_label="PO")
        po.status = PurchaseOrderStatus.PENDING_APPROVAL
    if po.status is PurchaseOrderStatus.PENDING_APPROVAL:
        transition(PO_TRANSITIONS, po.status, PurchaseOrderStatus.APPROVED, object_label="PO")
        po.status = PurchaseOrderStatus.APPROVED
        po.approved_at = datetime.now(UTC)
    transition(PO_TRANSITIONS, po.status, PurchaseOrderStatus.ISSUED, object_label="PO")
    po.status = PurchaseOrderStatus.ISSUED
    po.issued_at = datetime.now(UTC)
    po.version += 1
    session.flush()
    audit.record(
        session,
        actor=actor,
        action="purchase_order.issued",
        object_type="PurchaseOrder",
        object_id=po.id,
        organization_id=actor.organization_id,
        after={"status": po.status.value, "po_number": po.po_number},
    )
    return po


def received_quantity(session: Session, po_line_id: uuid.UUID) -> Decimal:
    total = session.scalar(
        select(func.coalesce(func.sum(GoodsReceiptLine.quantity_received), 0)).where(
            GoodsReceiptLine.purchase_order_line_id == po_line_id
        )
    )
    return Decimal(str(total or 0))


def invoiced_quantity(session: Session, po_line_id: uuid.UUID) -> Decimal:
    """Sum of quantities on invoices that are approved or posted."""
    from ..invoices.models import Invoice, InvoiceLine
    from ...core.state_machines import InvoiceStatus

    total = session.scalar(
        select(func.coalesce(func.sum(InvoiceLine.quantity), 0))
        .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
        .where(
            InvoiceLine.purchase_order_line_id == po_line_id,
            Invoice.status.in_(
                [InvoiceStatus.APPROVED, InvoiceStatus.POSTED, InvoiceStatus.PENDING_APPROVAL]
            ),
        )
    )
    return Decimal(str(total or 0))


def record_receipt(
    session: Session,
    *,
    actor: Actor,
    po_id: uuid.UUID,
    lines: list[dict],
    received_at: datetime | None = None,
    location: str | None = None,
    condition_notes: str | None = None,
    delivery_note_document_id: uuid.UUID | None = None,
    allow_over_receipt: bool = False,
) -> GoodsReceipt:
    actor.require(Perm.RECEIPT_CREATE)
    po = get_scoped(session, PurchaseOrder, po_id, actor.organization_id, label="purchase order")
    if po.status not in (
        PurchaseOrderStatus.ISSUED,
        PurchaseOrderStatus.ACKNOWLEDGED,
        PurchaseOrderStatus.PARTIALLY_RECEIVED,
    ):
        raise Conflict(
            f"receipts can only be recorded against an issued PO; status is {po.status.value}"
        )
    if not lines:
        raise ValidationFailed("a receipt needs at least one line")

    by_id = {line.id: line for line in po.lines}
    receipt = GoodsReceipt(
        organization_id=actor.organization_id,
        purchase_order_id=po.id,
        received_by=actor.user_id,
        received_at=received_at or datetime.now(UTC),
        location=location,
        condition_notes=condition_notes,
        delivery_note_document_id=delivery_note_document_id,
    )
    session.add(receipt)
    session.flush()

    for raw in lines:
        po_line_id = raw["purchase_order_line_id"]
        po_line = by_id.get(po_line_id)
        if po_line is None:
            raise ValidationFailed(f"PO line {po_line_id} does not belong to this purchase order")
        quantity = Decimal(str(raw["quantity_received"]))
        rejected = Decimal(str(raw.get("quantity_rejected", 0)))
        if quantity < 0 or rejected < 0:
            raise ValidationFailed("received and rejected quantities must be non-negative")
        already = received_quantity(session, po_line.id)
        if not allow_over_receipt and already + quantity > po_line.quantity_ordered:
            raise Conflict(
                f"receipt of {quantity} would exceed ordered quantity "
                f"{po_line.quantity_ordered} for '{po_line.description}' "
                f"({already} already received)"
            )
        session.add(
            GoodsReceiptLine(
                organization_id=actor.organization_id,
                goods_receipt_id=receipt.id,
                purchase_order_line_id=po_line.id,
                quantity_received=quantity,
                quantity_rejected=rejected,
                rejection_reason=raw.get("rejection_reason"),
            )
        )
    session.flush()

    fully = True
    for line in po.lines:
        if received_quantity(session, line.id) < line.quantity_ordered:
            fully = False
            break
    target = (
        PurchaseOrderStatus.FULLY_RECEIVED if fully else PurchaseOrderStatus.PARTIALLY_RECEIVED
    )
    if po.status is not target:
        transition(PO_TRANSITIONS, po.status, target, object_label="PO")
        po.status = target
    po.version += 1
    session.flush()

    audit.record(
        session,
        actor=actor,
        action="receipt.recorded",
        object_type="GoodsReceipt",
        object_id=receipt.id,
        organization_id=actor.organization_id,
        after={
            "po_id": str(po.id),
            "receipt_number": receipt.receipt_number,
            "status": po.status.value,
        },
    )
    return receipt


def get_po(session: Session, *, actor: Actor, po_id: uuid.UUID) -> PurchaseOrder:
    actor.require(Perm.PO_READ)
    return get_scoped(session, PurchaseOrder, po_id, actor.organization_id, label="purchase order")


def list_pos(session: Session, *, actor: Actor) -> list[PurchaseOrder]:
    actor.require(Perm.PO_READ)
    return list(
        session.scalars(
            select(PurchaseOrder)
            .where(PurchaseOrder.organization_id == actor.organization_id)
            .order_by(PurchaseOrder.created_at.desc())
        )
    )

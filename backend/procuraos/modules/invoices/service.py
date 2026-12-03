"""Invoice ingestion, matching, decisions and posting."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.errors import (
    ApprovalRequired,
    Conflict,
    ValidationFailed,
    VersionMismatch,
)
from ...core.money import Money
from ...core.permissions import Actor, Perm
from ...core.security import normalise_business_key, hash_bank_account
from ...core.state_machines import (
    INVOICE_TRANSITIONS,
    ApprovalDecision,
    InvoiceStatus,
    transition,
)
from ...db.scoping import get_scoped
from ...integrations import extraction
from ...integrations.storage import get_store
from ..audit import service as audit
from ..documents.models import Document, DocumentExtraction, DocumentKind, ScanStatus
from ..purchase_orders.models import PurchaseOrder
from ..purchase_orders.service import invoiced_quantity, received_quantity
from ..suppliers.models import Supplier
from ..suppliers.service import supplier_has_prior_payments
from .anomaly import (
    PriorInvoice,
    check_bank_detail_change,
    check_duplicates,
    check_extraction_confidence,
    check_outlier,
    check_round_number,
)
from .models import Invoice, InvoiceLine, MatchResult, MatchType, MatchOutcome, Approval
from .validation import (
    Exception_,
    InvoiceInput,
    InvoiceLineInput,
    MatchContext,
    MatchOutcome as ValidationOutcome,
    PoLineSnapshot,
    PoSnapshot,
    Severity,
    TolerancePolicy,
    match_to_purchase_order,
    validate_arithmetic,
    validate_dates,
    validate_required_fields,
)


def tolerance_policy(session: Session, organization_id: uuid.UUID) -> TolerancePolicy:
    from ..sourcing.models import EvaluationPolicy

    policy = session.scalar(
        select(EvaluationPolicy).where(
            EvaluationPolicy.organization_id == organization_id,
            EvaluationPolicy.is_active.is_(True),
        )
    )
    if policy is None:
        return TolerancePolicy()
    thresholds = policy.thresholds or {}
    return TolerancePolicy(
        price_variance_absolute=Decimal(str(thresholds.get("price_variance_absolute", "0.01"))),
        price_variance_percent=Decimal(str(thresholds.get("price_variance_percent", "0"))),
        quantity_variance_absolute=Decimal(
            str(thresholds.get("quantity_variance_absolute", "0"))
        ),
        tax_variance_absolute=Decimal(str(thresholds.get("tax_variance_absolute", "0.01"))),
        min_extraction_confidence=float(thresholds.get("min_extraction_confidence", 0.8)),
    )


def _validate_line_totals(lines: list[dict], currency: str) -> None:
    for position, raw in enumerate(lines):
        quantity = Decimal(str(raw["quantity"]))
        unit_price = Decimal(str(raw["unit_price"]))
        declared = Decimal(str(raw["line_total"]))
        derived = Money(quantity * unit_price, currency)
        if abs(derived.amount - declared) > Decimal("0.01"):
            raise ValidationFailed(
                f"line {position + 1}: declared total {declared} does not equal "
                f"quantity x unit price ({derived.amount})"
            )


def register_invoice(
    session: Session,
    *,
    actor: Actor,
    supplier_id: uuid.UUID,
    invoice_number: str,
    invoice_date: date,
    currency: str,
    lines: list[dict],
    subtotal: Decimal,
    tax_total: Decimal,
    total: Decimal,
    due_date: date | None = None,
    purchase_order_id: uuid.UUID | None = None,
    document_id: uuid.UUID | None = None,
    sha256: str | None = None,
    bank_account_number: str | None = None,
    extraction_confidence: float | None = 1.0,
) -> Invoice:
    actor.require(Perm.INVOICE_UPLOAD)
    supplier = get_scoped(session, Supplier, supplier_id, actor.organization_id, label="supplier")
    if not invoice_number.strip():
        raise ValidationFailed("invoice_number is required")
    if not lines:
        raise ValidationFailed("an invoice must contain at least one line")
    _validate_line_totals(lines, currency.upper())

    normalized = normalise_business_key(invoice_number)
    duplicate = session.scalar(
        select(Invoice).where(
            Invoice.organization_id == actor.organization_id,
            Invoice.supplier_id == supplier.id,
            Invoice.normalized_invoice_number == normalized,
        )
    )
    if duplicate is not None:
        raise Conflict(
            f"invoice {invoice_number} already exists for this supplier "
            f"({duplicate.id})"
        )
    if sha256:
        by_document = session.scalar(
            select(Invoice).where(
                Invoice.organization_id == actor.organization_id,
                Invoice.sha256 == sha256,
            )
        )
        if by_document is not None:
            raise Conflict("an invoice with this document hash already exists")

    if purchase_order_id is not None:
        po = get_scoped(
            session, PurchaseOrder, purchase_order_id, actor.organization_id,
            label="purchase order",
        )
        if po.supplier_id != supplier.id:
            raise ValidationFailed("invoice supplier does not match the purchase order supplier")

    invoice = Invoice(
        organization_id=actor.organization_id,
        supplier_id=supplier.id,
        created_by=actor.user_id,
        document_id=document_id,
        purchase_order_id=purchase_order_id,
        invoice_number=invoice_number.strip(),
        normalized_invoice_number=normalized,
        invoice_date=invoice_date,
        due_date=due_date,
        currency=currency.upper(),
        subtotal=subtotal,
        tax_total=tax_total,
        total=total,
        sha256=sha256,
        bank_account_hash=hash_bank_account(bank_account_number) if bank_account_number else None,
        status=InvoiceStatus.UPLOADED,
        extraction_confidence=extraction_confidence,
    )
    session.add(invoice)
    session.flush()

    for position, raw in enumerate(lines):
        po_line_id = raw.get("purchase_order_line_id")
        if po_line_id is not None and purchase_order_id is not None:
            po = session.get(PurchaseOrder, purchase_order_id)
            valid_ids = {line.id for line in po.lines} if po else set()
            if po_line_id not in valid_ids:
                raise ValidationFailed(
                    f"line {position + 1}: PO line does not belong to the linked PO"
                )
        session.add(
            InvoiceLine(
                organization_id=actor.organization_id,
                invoice_id=invoice.id,
                purchase_order_line_id=po_line_id,
                position=position,
                description=raw["description"].strip(),
                quantity=Decimal(str(raw["quantity"])),
                unit_price=Decimal(str(raw["unit_price"])),
                tax_percent=(
                    Decimal(str(raw["tax_percent"])) if raw.get("tax_percent") is not None else None
                ),
                line_total=Decimal(str(raw["line_total"])),
                provenance=raw.get("provenance", {"source": "manual"}),
            )
        )
    session.flush()

    audit.record(
        session,
        actor=actor,
        action="invoice.registered",
        object_type="Invoice",
        object_id=invoice.id,
        organization_id=actor.organization_id,
        after={
            "invoice_number": invoice.invoice_number,
            "total": str(invoice.total),
            "currency": invoice.currency,
        },
    )
    return invoice


def upload_invoice_document(
    session: Session,
    *,
    actor: Actor,
    supplier_id: uuid.UUID,
    filename: str,
    data: bytes,
    purchase_order_id: uuid.UUID | None = None,
) -> Invoice:
    actor.require(Perm.INVOICE_UPLOAD)
    supplier = get_scoped(session, Supplier, supplier_id, actor.organization_id, label="supplier")
    media_type = extraction.media_type_for(filename)
    store = get_store()
    stored = store.put(organization_id=actor.organization_id, data=data, filename=filename)

    existing = session.scalar(
        select(Document).where(
            Document.organization_id == actor.organization_id, Document.sha256 == stored.sha256
        )
    )
    if existing is not None:
        raise Conflict("this exact document has already been uploaded")

    document = Document(
        organization_id=actor.organization_id,
        kind=DocumentKind.INVOICE,
        object_key=stored.object_key,
        original_filename=filename,
        media_type=media_type,
        size_bytes=stored.size_bytes,
        sha256=stored.sha256,
        scan_status=ScanStatus.UNSCANNED,
        uploaded_by=actor.user_id,
    )
    session.add(document)
    session.flush()

    extracted = extraction.extract_invoice(filename, data)
    session.add(
        DocumentExtraction(
            organization_id=actor.organization_id,
            document_id=document.id,
            revision=1,
            method="table-parser",
            text=extraction.extract_text(filename, data).text,
            confidence=extracted.confidence,
            warnings={"warnings": extracted.warnings, "injection_hits": extracted.injection_hits},
        )
    )

    if not extracted.invoice_number:
        raise ValidationFailed(
            "could not find an invoice number in the document; provide it manually"
        )
    invoice_date = _parse_date(extracted.invoice_date) or date.today()

    invoice = Invoice(
        organization_id=actor.organization_id,
        supplier_id=supplier.id,
        created_by=actor.user_id,
        document_id=document.id,
        purchase_order_id=purchase_order_id,
        invoice_number=extracted.invoice_number,
        normalized_invoice_number=normalise_business_key(extracted.invoice_number),
        invoice_date=invoice_date,
        due_date=_parse_date(extracted.due_date),
        currency=(extracted.currency or supplier.currency).upper(),
        subtotal=extracted.subtotal or Decimal("0"),
        tax_total=extracted.tax_total or Decimal("0"),
        total=extracted.total or Decimal("0"),
        sha256=stored.sha256,
        status=InvoiceStatus.EXTRACTING,
        extraction_confidence=extracted.confidence,
    )
    session.add(invoice)
    session.flush()

    for position, line in enumerate(extracted.lines):
        session.add(
            InvoiceLine(
                organization_id=actor.organization_id,
                invoice_id=invoice.id,
                position=position,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                tax_percent=line.tax_percent,
                line_total=line.line_total,
                provenance={**line.provenance, "document_id": str(document.id)},
            )
        )

    if extracted.confidence < 0.8 or extracted.warnings:
        invoice.status = InvoiceStatus.NEEDS_REVIEW
    session.flush()

    audit.record(
        session,
        actor=actor,
        action="invoice.document_uploaded",
        object_type="Invoice",
        object_id=invoice.id,
        organization_id=actor.organization_id,
        after={
            "document_id": str(document.id),
            "status": invoice.status.value,
            "confidence": extracted.confidence,
            "injection_hits": extracted.injection_hits,
        },
    )
    return invoice


def _parse_date(value: str | None) -> date | None:
    if not value:
        return None
    text = value.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _po_snapshot(session: Session, po: PurchaseOrder) -> PoSnapshot:
    return PoSnapshot(
        po_number=po.po_number,
        supplier_id=str(po.supplier_id),
        currency=po.currency,
        lines=[
            PoLineSnapshot(
                position=line.position,
                description=line.description,
                quantity_ordered=line.quantity_ordered,
                unit_price=line.unit_price,
                quantity_received=received_quantity(session, line.id),
                quantity_invoiced=invoiced_quantity(session, line.id),
            )
            for line in po.lines
        ],
    )


def run_match(session: Session, *, actor: Actor, invoice_id: uuid.UUID) -> MatchResult:
    """Deterministic two- or three-way match. Never approves anything."""
    actor.require(Perm.INVOICE_REVIEW)
    invoice = get_scoped(session, Invoice, invoice_id, actor.organization_id, label="invoice")
    supplier = session.get(Supplier, invoice.supplier_id)
    if supplier is None:
        raise ValidationFailed("invoice references a missing supplier")

    if invoice.status is InvoiceStatus.UPLOADED:
        transition(INVOICE_TRANSITIONS, invoice.status, InvoiceStatus.EXTRACTING, object_label="invoice")
        invoice.status = InvoiceStatus.EXTRACTING
    if invoice.status is InvoiceStatus.EXTRACTING:
        transition(INVOICE_TRANSITIONS, invoice.status, InvoiceStatus.MATCH_PENDING, object_label="invoice")
        invoice.status = InvoiceStatus.MATCH_PENDING
    if invoice.status is InvoiceStatus.NEEDS_REVIEW:
        raise Conflict("invoice needs extraction review before matching")
    if invoice.status is not InvoiceStatus.MATCH_PENDING:
        raise Conflict(f"invoice cannot be matched in status {invoice.status.value}")

    policy = tolerance_policy(session, actor.organization_id)

    po = session.get(PurchaseOrder, invoice.purchase_order_id) if invoice.purchase_order_id else None
    invoice_input = InvoiceInput(
        invoice_number=invoice.invoice_number,
        currency=invoice.currency,
        invoice_date=invoice.invoice_date,
        due_date=invoice.due_date,
        subtotal=invoice.subtotal,
        tax_total=invoice.tax_total,
        total=invoice.total,
        extraction_confidence=invoice.extraction_confidence,
        lines=[
            InvoiceLineInput(
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                line_total=line.line_total,
                tax_percent=line.tax_percent,
                position=line.position,
            )
            for line in invoice.lines
        ],
    )

    findings: list[Exception_] = []
    findings.extend(validate_required_fields(invoice_input))
    findings.extend(validate_arithmetic(invoice_input, policy))
    findings.extend(validate_dates(invoice_input, today=date.today()))

    require_receipt = po is not None
    findings.extend(
        match_to_purchase_order(
            MatchContext(
                invoice=invoice_input,
                invoice_supplier_id=str(supplier.id),
                po=_po_snapshot(session, po) if po is not None else None,
                policy=policy,
                require_receipt=require_receipt,
            )
        )
    )

    prior_rows = list(
        session.scalars(
            select(Invoice).where(
                Invoice.organization_id == actor.organization_id,
                Invoice.supplier_id == supplier.id,
                Invoice.id != invoice.id,
            )
        )
    )
    findings.extend(
        check_duplicates(
            invoice_number=invoice.invoice_number,
            normalized_number=invoice.normalized_invoice_number,
            total=invoice.total,
            invoice_date=invoice.invoice_date,
            sha256=invoice.sha256,
            prior=[
                PriorInvoice(
                    invoice_number=p.invoice_number,
                    normalized_number=p.normalized_invoice_number,
                    total=p.total,
                    invoice_date=p.invoice_date,
                    sha256=p.sha256,
                )
                for p in prior_rows
            ],
        )
    )

    history = [
        p.total
        for p in prior_rows
        if p.status in (InvoiceStatus.APPROVED, InvoiceStatus.POSTED)
    ]
    findings.extend(check_outlier(total=invoice.total, history=history, policy=policy))
    findings.extend(
        check_bank_detail_change(
            current_hash=invoice.bank_account_hash,
            stored_hash=supplier.bank_account_hash,
            supplier_has_prior_payments=supplier_has_prior_payments(session, supplier.id),
        )
    )
    findings.extend(check_round_number(total=invoice.total, policy=policy))
    findings.extend(
        check_extraction_confidence(
            confidence=invoice.extraction_confidence, policy=policy
        )
    )

    blocking = [f for f in findings if f.blocks_posting]
    review = [f for f in findings if f.requires_review]
    outcome = ValidationOutcome(
        findings=findings,
        match_type="THREE_WAY" if require_receipt else "TWO_WAY",
    )

    match = MatchResult(
        organization_id=actor.organization_id,
        invoice_id=invoice.id,
        purchase_order_id=po.id if po else None,
        match_type=MatchType.THREE_WAY if require_receipt else MatchType.TWO_WAY,
        outcome=MatchOutcome.EXCEPTION if (blocking or review) else MatchOutcome.MATCHED,
        variances=[f.to_dict() for f in findings],
        summary=(
            "Matched with no exceptions."
            if not findings
            else f"{len(blocking)} blocking, {len(review)} review-required finding(s)"
        ),
    )
    session.add(match)

    before = invoice.status
    target = InvoiceStatus.EXCEPTION if (blocking or review) else InvoiceStatus.MATCHED
    transition(INVOICE_TRANSITIONS, invoice.status, target, object_label="invoice")
    invoice.status = target
    invoice.version += 1
    session.flush()

    audit.record(
        session,
        actor=actor,
        action="invoice.matched",
        object_type="Invoice",
        object_id=invoice.id,
        organization_id=actor.organization_id,
        before={"status": before.value},
        after={
            "status": target.value,
            "match_outcome": match.outcome.value,
            "findings": [f.code.value for f in findings],
        },
        before_version=invoice.version - 1,
        after_version=invoice.version,
    )
    return match


def decide_invoice(
    session: Session,
    *,
    actor: Actor,
    invoice_id: uuid.UUID,
    decision: ApprovalDecision,
    reason: str,
    expected_version: int | None = None,
) -> Invoice:
    """Record a human decision bound to the invoice's current version."""
    actor.require(Perm.INVOICE_DECIDE)
    invoice = get_scoped(session, Invoice, invoice_id, actor.organization_id, label="invoice")
    if decision is ApprovalDecision.PENDING:
        raise ValidationFailed("decision must be APPROVED or REJECTED")
    if not reason.strip():
        raise ValidationFailed("a decision reason is required")
    if expected_version is not None and invoice.version != expected_version:
        raise VersionMismatch(
            f"invoice is at version {invoice.version}, not {expected_version}"
        )
    if invoice.status not in (
        InvoiceStatus.MATCHED, InvoiceStatus.EXCEPTION, InvoiceStatus.PENDING_APPROVAL
    ):
        raise Conflict(f"invoice cannot be decided in status {invoice.status.value}")

    # Separation of duties: neither the invoice creator nor the document
    # uploader may approve it.
    if invoice.created_by == actor.user_id:
        from ...core.errors import SeparationOfDutiesViolation

        raise SeparationOfDutiesViolation(
            "the user who created the invoice cannot also approve it"
        )
    if invoice.document_id:
        document = session.get(Document, invoice.document_id)
        if document is not None and document.uploaded_by == actor.user_id:
            from ...core.errors import SeparationOfDutiesViolation

            raise SeparationOfDutiesViolation(
                "the user who uploaded the invoice cannot also approve it"
            )

    if invoice.status in (InvoiceStatus.MATCHED, InvoiceStatus.EXCEPTION):
        transition(INVOICE_TRANSITIONS, invoice.status, InvoiceStatus.PENDING_APPROVAL, object_label="invoice")
        invoice.status = InvoiceStatus.PENDING_APPROVAL

    target = (
        InvoiceStatus.APPROVED if decision is ApprovalDecision.APPROVED else InvoiceStatus.REJECTED
    )
    transition(INVOICE_TRANSITIONS, invoice.status, target, object_label="invoice")

    approval = Approval(
        organization_id=actor.organization_id,
        object_type="Invoice",
        object_id=invoice.id,
        object_version=invoice.version + 1,
        approver_id=actor.user_id,
        decision=decision,
        reason=reason.strip(),
        decided_at=datetime.now(UTC),
        amount=invoice.total,
        currency=invoice.currency,
    )
    session.add(approval)

    before_version = invoice.version
    invoice.status = target
    invoice.version += 1
    session.flush()

    audit.record(
        session,
        actor=actor,
        action=f"invoice.{decision.value.lower()}",
        object_type="Invoice",
        object_id=invoice.id,
        organization_id=actor.organization_id,
        before={"status": InvoiceStatus.PENDING_APPROVAL.value},
        after={"status": target.value, "approval_id": str(approval.id)},
        before_version=before_version,
        after_version=invoice.version,
        metadata={"reason": reason.strip()},
    )
    return invoice


def get_invoice(session: Session, *, actor: Actor, invoice_id: uuid.UUID) -> Invoice:
    actor.require(Perm.INVOICE_READ)
    return get_scoped(session, Invoice, invoice_id, actor.organization_id, label="invoice")


def list_invoices(session: Session, *, actor: Actor) -> list[Invoice]:
    actor.require(Perm.INVOICE_READ)
    return list(
        session.scalars(
            select(Invoice)
            .where(Invoice.organization_id == actor.organization_id)
            .order_by(Invoice.created_at.desc())
        )
    )

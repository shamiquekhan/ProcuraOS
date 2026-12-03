"""Quote registration, document upload and extraction review."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core.errors import Conflict, ValidationFailed
from ...core.money import Money
from ...core.permissions import Actor, Perm
from ...core.state_machines import QUOTE_TRANSITIONS, QuoteStatus, RFQStatus, transition
from ...db.scoping import get_scoped
from ...integrations import extraction
from ...integrations.storage import get_store
from ..audit import service as audit
from ..documents.models import Document, DocumentExtraction, DocumentKind, ScanStatus
from ..sourcing.models import RFQ, RFQSupplier, RFQSupplierStatus
from ..suppliers.models import Supplier
from .models import CostType, Quote, QuoteCost, QuoteLine
from .normalization import normalize_currency, normalize_unit


def _next_version(session: Session, rfq_id: uuid.UUID, supplier_id: uuid.UUID) -> int:
    current = session.scalar(
        select(func.max(Quote.version)).where(
            Quote.rfq_id == rfq_id, Quote.supplier_id == supplier_id
        )
    )
    return int(current or 0) + 1


def _ensure_can_quote(session: Session, rfq: RFQ, supplier_id: uuid.UUID) -> None:
    if rfq.status not in (RFQStatus.OPEN, RFQStatus.CLOSED, RFQStatus.EVALUATION):
        raise Conflict(
            f"quotes can only be recorded against an open or closed RFQ; "
            f"RFQ is {rfq.status.value}"
        )
    invitation = session.scalar(
        select(RFQSupplier).where(
            RFQSupplier.rfq_id == rfq.id, RFQSupplier.supplier_id == supplier_id
        )
    )
    if invitation is None:
        raise ValidationFailed("supplier was not invited to this RFQ")


def register_quote(
    session: Session,
    *,
    actor: Actor,
    rfq_id: uuid.UUID,
    supplier_id: uuid.UUID,
    currency: str,
    lines: list[dict],
    quote_number: str | None = None,
    quote_date: date | None = None,
    valid_until: date | None = None,
    payment_terms: str | None = None,
    incoterm: str | None = None,
    delivery_days: int | None = None,
    warranty_months: int | None = None,
    costs: list[dict] | None = None,
    document_id: uuid.UUID | None = None,
    extraction_confidence: float | None = None,
) -> Quote:
    """Record a quote version. Line totals are *derived* and checked, not trusted."""
    actor.require(Perm.QUOTE_UPLOAD)
    rfq = get_scoped(session, RFQ, rfq_id, actor.organization_id, label="RFQ")
    supplier = get_scoped(session, Supplier, supplier_id, actor.organization_id, label="supplier")
    _ensure_can_quote(session, rfq, supplier.id)

    currency = normalize_currency(currency) or ""
    if not currency:
        raise ValidationFailed(f"unsupported or missing currency {currency!r}")
    if not lines:
        raise ValidationFailed("a quote must contain at least one line")

    quote = Quote(
        organization_id=actor.organization_id,
        rfq_id=rfq.id,
        supplier_id=supplier.id,
        document_id=document_id,
        version=_next_version(session, rfq.id, supplier.id),
        quote_number=quote_number,
        quote_date=quote_date,
        valid_until=valid_until,
        currency=currency,
        payment_terms=payment_terms,
        incoterm=incoterm,
        delivery_days=delivery_days,
        warranty_months=warranty_months,
        status=QuoteStatus.RECEIVED,
        extraction_confidence=extraction_confidence,
    )
    session.add(quote)
    session.flush()

    for position, raw in enumerate(lines):
        quantity = Decimal(str(raw["quantity"]))
        unit_price = Decimal(str(raw["unit_price"]))
        if quantity <= 0:
            raise ValidationFailed(f"line {position + 1}: quantity must be positive")
        if unit_price < 0:
            raise ValidationFailed(f"line {position + 1}: unit price must not be negative")
        derived = Money(unit_price * quantity, currency)
        declared = raw.get("line_total")
        if declared is not None:
            declared_money = Money(Decimal(str(declared)), currency)
            if abs(declared_money.amount - derived.amount) > Decimal("0.01"):
                raise ValidationFailed(
                    f"line {position + 1}: declared total {declared_money.amount} "
                    f"does not equal quantity x unit price ({derived.amount})"
                )
        session.add(
            QuoteLine(
                organization_id=actor.organization_id,
                quote_id=quote.id,
                request_line_id=raw.get("request_line_id"),
                position=position,
                item_code=raw.get("item_code"),
                description=raw["description"].strip(),
                quantity=quantity,
                unit=normalize_unit(raw.get("unit", "pcs")) or "pcs",
                unit_price=unit_price,
                tax_percent=(
                    Decimal(str(raw["tax_percent"])) if raw.get("tax_percent") is not None else None
                ),
                line_total=derived.amount,
                lead_time_days=raw.get("lead_time_days"),
                meets_specification=raw.get("meets_specification"),
                spec_notes=raw.get("spec_notes"),
                provenance=raw.get("provenance", {"source": "manual"}),
            )
        )

    for raw in costs or []:
        cost_currency = normalize_currency(raw.get("currency", currency)) or currency
        if cost_currency != currency:
            raise ValidationFailed("quote costs must use the quote currency")
        session.add(
            QuoteCost(
                organization_id=actor.organization_id,
                quote_id=quote.id,
                cost_type=CostType(raw["cost_type"]),
                amount=Decimal(str(raw["amount"])),
                currency=cost_currency,
                is_recoverable=bool(raw.get("is_recoverable", False)),
                notes=raw.get("notes"),
                provenance=raw.get("provenance", {"source": "manual"}),
            )
        )

    quote.status = QuoteStatus.VALIDATED
    invitation = session.scalar(
        select(RFQSupplier).where(
            RFQSupplier.rfq_id == rfq.id, RFQSupplier.supplier_id == supplier.id
        )
    )
    if invitation:
        invitation.status = RFQSupplierStatus.QUOTED
        invitation.responded_at = datetime.now(UTC)
    session.flush()

    audit.record(
        session,
        actor=actor,
        action="quote.registered",
        object_type="Quote",
        object_id=quote.id,
        organization_id=actor.organization_id,
        after={
            "rfq_id": str(rfq.id),
            "supplier_id": str(supplier.id),
            "version": quote.version,
            "currency": quote.currency,
        },
    )
    return quote


def upload_quote_document(
    session: Session,
    *,
    actor: Actor,
    rfq_id: uuid.UUID,
    supplier_id: uuid.UUID,
    filename: str,
    data: bytes,
) -> Quote:
    """Store the original, extract a table, and create a draft quote for review.

    The original bytes are never modified. Extracted values are a separate
    artifact, and the quote is created in ``NEEDS_REVIEW`` when extraction is
    incomplete or low confidence.
    """
    actor.require(Perm.QUOTE_UPLOAD)
    rfq = get_scoped(session, RFQ, rfq_id, actor.organization_id, label="RFQ")
    supplier = get_scoped(session, Supplier, supplier_id, actor.organization_id, label="supplier")
    _ensure_can_quote(session, rfq, supplier.id)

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
        kind=DocumentKind.QUOTE,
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

    extracted = extraction.extract_quote(filename, data)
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

    currency = normalize_currency(extracted.currency) or rfq.currency
    quote = Quote(
        organization_id=actor.organization_id,
        rfq_id=rfq.id,
        supplier_id=supplier.id,
        document_id=document.id,
        version=_next_version(session, rfq.id, supplier.id),
        quote_number=None,
        valid_until=None,
        currency=currency,
        payment_terms=extracted.payment_terms,
        delivery_days=extracted.delivery_days,
        status=QuoteStatus.EXTRACTION_PENDING,
        extraction_confidence=extracted.confidence,
    )
    session.add(quote)
    session.flush()

    for position, line in enumerate(extracted.lines):
        session.add(
            QuoteLine(
                organization_id=actor.organization_id,
                quote_id=quote.id,
                position=position,
                item_code=line.item_code,
                description=line.description,
                quantity=line.quantity,
                unit=normalize_unit(line.unit) or "pcs",
                unit_price=line.unit_price,
                tax_percent=line.tax_percent,
                line_total=line.line_total,
                lead_time_days=line.lead_time_days,
                provenance={**line.provenance, "document_id": str(document.id)},
            )
        )

    if extracted.confidence >= 0.8 and not extracted.warnings:
        quote.status = QuoteStatus.VALIDATED
    else:
        quote.status = QuoteStatus.NEEDS_REVIEW
        quote.review_notes = "; ".join(extracted.warnings)[:4000]
    session.flush()

    audit.record(
        session,
        actor=actor,
        action="quote.document_uploaded",
        object_type="Quote",
        object_id=quote.id,
        organization_id=actor.organization_id,
        after={
            "document_id": str(document.id),
            "status": quote.status.value,
            "confidence": extracted.confidence,
            "injection_hits": extracted.injection_hits,
        },
    )
    return quote


def validate_quote(
    session: Session, *, actor: Actor, quote_id: uuid.UUID, notes: str | None = None
) -> Quote:
    """Promote a reviewed quote to VALIDATED. Review is a human action."""
    actor.require(Perm.QUOTE_REVIEW)
    quote = get_scoped(session, Quote, quote_id, actor.organization_id, label="quote")
    transition(QUOTE_TRANSITIONS, quote.status, QuoteStatus.VALIDATED, object_label="quote")
    quote.status = QuoteStatus.VALIDATED
    quote.review_notes = notes or quote.review_notes
    quote.version += 1
    session.flush()
    audit.record(
        session,
        actor=actor,
        action="quote.validated",
        object_type="Quote",
        object_id=quote.id,
        organization_id=actor.organization_id,
        after={"status": quote.status.value},
        metadata={"notes": notes},
    )
    return quote


def get_quote(session: Session, *, actor: Actor, quote_id: uuid.UUID) -> Quote:
    actor.require(Perm.RFQ_READ)
    return get_scoped(session, Quote, quote_id, actor.organization_id, label="quote")


def list_quotes(session: Session, *, actor: Actor, rfq_id: uuid.UUID) -> list[Quote]:
    actor.require(Perm.RFQ_READ)
    return list(
        session.scalars(
            select(Quote)
            .where(
                Quote.organization_id == actor.organization_id,
                Quote.rfq_id == rfq_id,
            )
            .order_by(Quote.supplier_id, Quote.version.desc())
        )
    )

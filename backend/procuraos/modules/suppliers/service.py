"""Supplier directory: create, import, search, evidence."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...core.errors import Conflict, PermissionDenied, ValidationFailed
from ...core.permissions import Actor, Perm
from ...core.security import hash_bank_account, normalise_business_key
from ..audit import service as audit
from .models import (
    EvidenceType,
    RiskStatus,
    Supplier,
    SupplierContact,
    SupplierEvidence,
    SupplierStatus,
    VerifiedStatus,
)

REQUIRED_IMPORT_COLUMNS = {"legal_name"}


def _normalise_name(name: str) -> str:
    return "".join(ch for ch in name.lower() if ch.isalnum())


def create_supplier(
    session: Session,
    *,
    actor: Actor,
    legal_name: str,
    display_name: str | None = None,
    tax_identifier: str | None = None,
    country: str | None = None,
    region: str | None = None,
    city: str | None = None,
    typical_lead_time_days: int | None = None,
    capacity_units: int | None = None,
    currency: str = "USD",
    payment_terms: str | None = None,
    minimum_order_value: Decimal | None = None,
    notes: str | None = None,
    status: SupplierStatus = SupplierStatus.ACTIVE,
) -> Supplier:
    actor.require(Perm.SUPPLIER_WRITE)
    if not legal_name.strip():
        raise ValidationFailed("legal_name is required")

    normalized_tax = normalise_business_key(tax_identifier) if tax_identifier else None
    if normalized_tax:
        existing = session.scalar(
            select(Supplier).where(
                Supplier.organization_id == actor.organization_id,
                Supplier.normalized_tax_id == normalized_tax,
            )
        )
        if existing:
            raise Conflict(f"supplier with tax id {tax_identifier} already exists")

    supplier = Supplier(
        organization_id=actor.organization_id,
        legal_name=legal_name.strip(),
        display_name=(display_name or legal_name).strip(),
        normalized_legal_name=_normalise_name(legal_name),
        tax_identifier=tax_identifier,
        normalized_tax_id=normalized_tax,
        country=country.upper() if country else None,
        region=region,
        city=city,
        typical_lead_time_days=typical_lead_time_days,
        capacity_units=capacity_units,
        currency=currency.upper(),
        payment_terms=payment_terms,
        minimum_order_value=minimum_order_value,
        notes=notes,
        status=status,
    )
    session.add(supplier)
    session.flush()

    audit.record(
        session,
        actor=actor,
        action="supplier.created",
        object_type="Supplier",
        object_id=supplier.id,
        organization_id=actor.organization_id,
        after={"legal_name": supplier.legal_name, "status": supplier.status.value},
    )
    return supplier


def add_contact(
    session: Session, *, actor: Actor, supplier_id: uuid.UUID, name: str,
    email: str | None, phone: str | None = None, role_title: str | None = None,
    is_primary: bool = False,
) -> SupplierContact:
    actor.require(Perm.SUPPLIER_WRITE)
    from ...db.scoping import get_scoped

    supplier = get_scoped(session, Supplier, supplier_id, actor.organization_id, label="supplier")
    contact = SupplierContact(
        organization_id=actor.organization_id,
        supplier_id=supplier.id,
        name=name.strip(),
        email=email.strip().lower() if email else None,
        phone=phone,
        role_title=role_title,
        is_primary=is_primary,
    )
    session.add(contact)
    session.flush()
    return contact


def record_evidence(
    session: Session,
    *,
    actor: Actor,
    supplier_id: uuid.UUID,
    evidence_type: EvidenceType,
    observed_value: str,
    source_uri: str | None = None,
    document_id: uuid.UUID | None = None,
    verified_status: VerifiedStatus = VerifiedStatus.UNVERIFIED,
    confidence: float | None = None,
    valid_until: date | None = None,
) -> SupplierEvidence:
    actor.require(Perm.SUPPLIER_WRITE)
    from ...db.scoping import get_scoped

    supplier = get_scoped(session, Supplier, supplier_id, actor.organization_id, label="supplier")
    evidence = SupplierEvidence(
        organization_id=actor.organization_id,
        supplier_id=supplier.id,
        evidence_type=evidence_type,
        observed_value=observed_value,
        source_uri=source_uri,
        document_id=document_id,
        verified_status=verified_status,
        confidence=Decimal(str(confidence)) if confidence is not None else None,
        valid_until=valid_until,
        recorded_by=actor.user_id,
    )
    session.add(evidence)
    session.flush()
    return evidence


def update_bank_details(
    session: Session, *, actor: Actor, supplier_id: uuid.UUID, bank_account_number: str
) -> Supplier:
    """Changing bank details is deliberately separate and always audited.

    A changed account does not take effect for invoices already in flight; the
    invoice matcher flags the mismatch until a human clears it.
    """
    if not (
        actor.has(Perm.SUPPLIER_WRITE)
        or actor.has(Perm.AWARD_DECIDE)
        or actor.is_admin()
    ):
        raise PermissionDenied("changing bank details requires supplier write access")
    if not actor.has(Perm.AWARD_DECIDE) and not actor.is_admin():
        raise PermissionDenied(
            "bank detail changes require an administrator or approver role"
        )
    from ...db.scoping import get_scoped

    account_hash = hash_bank_account(bank_account_number)
    supplier = get_scoped(session, Supplier, supplier_id, actor.organization_id, label="supplier")
    changed = supplier.bank_account_hash is not None and supplier.bank_account_hash != account_hash
    before = supplier.bank_account_hash
    supplier.bank_account_hash = account_hash
    session.flush()
    audit.record(
        session,
        actor=actor,
        action="supplier.bank_details_changed" if changed else "supplier.bank_details_set",
        object_type="Supplier",
        object_id=supplier.id,
        organization_id=actor.organization_id,
        before={"bank_hash_prefix": (before or "")[:8]},
        after={"bank_hash_prefix": account_hash[:8]},
        metadata={"requires_downstream_review": changed},
    )
    return supplier


def search_suppliers(
    session: Session,
    *,
    actor: Actor,
    query: str | None = None,
    status: SupplierStatus | None = None,
    limit: int = 50,
) -> list[Supplier]:
    actor.require(Perm.SUPPLIER_READ)
    stmt = select(Supplier).where(Supplier.organization_id == actor.organization_id)
    if query:
        needle = _normalise_name(query)
        stmt = stmt.where(
            Supplier.normalized_legal_name.contains(needle)
            | Supplier.display_name.ilike(f"%{query}%")
        )
    if status is not None:
        stmt = stmt.where(Supplier.status == status)
    return list(session.scalars(stmt.order_by(Supplier.legal_name).limit(min(limit, 200))))


def import_suppliers_csv(
    session: Session, *, actor: Actor, filename: str, data: bytes
) -> dict:
    """Import a CSV. Validates every row before writing any of them.

    Duplicate detection runs on normalised tax id and normalised legal name.
    Rows that collide with existing suppliers are reported, not silently merged.
    """
    actor.require(Perm.SUPPLIER_WRITE)
    if not filename.lower().endswith((".csv", ".txt")):
        raise ValidationFailed("only CSV supplier imports are supported in this build")

    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValidationFailed("supplier CSV must be UTF-8 encoded") from exc

    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ValidationFailed("supplier CSV has no header row")
    headers = {h.strip().lower() for h in reader.fieldnames}
    missing = REQUIRED_IMPORT_COLUMNS - headers
    if missing:
        raise ValidationFailed(f"supplier CSV is missing required columns: {sorted(missing)}")

    existing = list(session.scalars(select(Supplier).where(Supplier.organization_id == actor.organization_id)))
    by_tax = {s.normalized_tax_id for s in existing if s.normalized_tax_id}
    by_name = {s.normalized_legal_name for s in existing}

    errors: list[dict] = []
    prepared: list[dict] = []
    seen_tax: set[str] = set()
    seen_name: set[str] = set()

    for row_number, row in enumerate(reader, start=2):
        legal_name = (row.get("legal_name") or "").strip()
        if not legal_name:
            errors.append({"row": row_number, "error": "legal_name is empty"})
            continue
        tax = (row.get("tax_identifier") or "").strip() or None
        norm_tax = normalise_business_key(tax) if tax else None
        norm_name = _normalise_name(legal_name)

        if norm_tax and (norm_tax in by_tax or norm_tax in seen_tax):
            errors.append({"row": row_number, "error": f"duplicate tax id {tax}"})
            continue
        if norm_name in by_name or norm_name in seen_name:
            errors.append({"row": row_number, "error": f"duplicate supplier name {legal_name}"})
            continue

        try:
            lead = int(row["typical_lead_time_days"]) if row.get("typical_lead_time_days") else None
            capacity = int(row["capacity_units"]) if row.get("capacity_units") else None
        except ValueError:
            errors.append({"row": row_number, "error": "lead time and capacity must be integers"})
            continue

        if norm_tax:
            seen_tax.add(norm_tax)
        seen_name.add(norm_name)
        prepared.append(
            {
                "legal_name": legal_name,
                "display_name": (row.get("display_name") or legal_name).strip(),
                "tax_identifier": tax,
                "normalized_tax_id": norm_tax,
                "country": (row.get("country") or "").upper() or None,
                "region": (row.get("region") or "").strip() or None,
                "city": (row.get("city") or "").strip() or None,
                "typical_lead_time_days": lead,
                "capacity_units": capacity,
                "currency": (row.get("currency") or "USD").upper(),
                "payment_terms": (row.get("payment_terms") or "").strip() or None,
                "notes": (row.get("notes") or "").strip() or None,
            }
        )

    if errors:
        # All-or-nothing: a partially imported supplier list is harder to reason
        # about than a rejected file the user can fix.
        return {"imported": 0, "rejected": len(errors), "errors": errors, "committed": False}

    created: list[Supplier] = []
    for item in prepared:
        supplier = Supplier(
            organization_id=actor.organization_id,
            normalized_legal_name=_normalise_name(item["legal_name"]),
            status=SupplierStatus.ACTIVE,
            risk_status=RiskStatus.UNASSESSED,
            **{k: v for k, v in item.items() if k != "legal_name"},
            legal_name=item["legal_name"],
        )
        session.add(supplier)
        created.append(supplier)
    session.flush()

    audit.record(
        session,
        actor=actor,
        action="supplier.imported",
        object_type="Supplier",
        object_id=None,
        organization_id=actor.organization_id,
        after={"count": len(created)},
        metadata={"filename": filename},
    )
    return {"imported": len(created), "rejected": 0, "errors": [], "committed": True}


def supplier_has_prior_payments(session: Session, supplier_id: uuid.UUID) -> bool:
    """Whether any invoice from this supplier has been approved or posted."""
    from ..invoices.models import Invoice
    from ...core.state_machines import InvoiceStatus

    count = session.scalar(
        select(func.count(Invoice.id)).where(
            Invoice.supplier_id == supplier_id,
            Invoice.status.in_([InvoiceStatus.APPROVED, InvoiceStatus.POSTED]),
        )
    )
    return bool(count)

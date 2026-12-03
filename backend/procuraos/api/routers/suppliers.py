"""Supplier directory."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy.orm import Session

from ...core.config import get_settings
from ...core.errors import UploadTooLarge
from ...core.permissions import Actor, Perm
from ...db.scoping import get_scoped
from ...modules.suppliers import service as suppliers
from ...modules.suppliers.models import EvidenceType, Supplier, SupplierStatus, VerifiedStatus
from .. import serializers
from ..deps import current_actor, db_session
from ..schemas import BankDetailsIn, ContactIn, EvidenceIn, SupplierIn

router = APIRouter(prefix="/suppliers", tags=["suppliers"])


@router.post("", status_code=201)
def create_supplier(
    payload: SupplierIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    supplier = suppliers.create_supplier(
        session,
        actor=actor,
        legal_name=payload.legal_name,
        display_name=payload.display_name,
        tax_identifier=payload.tax_identifier,
        country=payload.country,
        region=payload.region,
        city=payload.city,
        typical_lead_time_days=payload.typical_lead_time_days,
        capacity_units=payload.capacity_units,
        currency=payload.currency,
        payment_terms=payload.payment_terms,
        minimum_order_value=payload.minimum_order_value,
        notes=payload.notes,
    )
    return serializers.supplier_dict(supplier, include_relations=True)


@router.get("")
def list_suppliers(
    q: str | None = Query(default=None, max_length=200),
    status: SupplierStatus | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    rows = suppliers.search_suppliers(
        session, actor=actor, query=q, status=status, limit=limit
    )
    return {"suppliers": [serializers.supplier_dict(s) for s in rows]}


@router.get("/{supplier_id}")
def get_supplier(
    supplier_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    actor.require(Perm.SUPPLIER_READ)
    supplier = get_scoped(
        session, Supplier, supplier_id, actor.organization_id, label="supplier"
    )
    return serializers.supplier_dict(supplier, include_relations=True)


@router.post("/import", status_code=201)
async def import_suppliers(
    file: UploadFile = File(...),
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    settings = get_settings()
    data = await file.read()
    if len(data) > settings.max_upload_bytes:
        raise UploadTooLarge("supplier import exceeds the configured upload limit")
    return suppliers.import_suppliers_csv(
        session, actor=actor, filename=file.filename or "suppliers.csv", data=data
    )


@router.post("/{supplier_id}/contacts", status_code=201)
def add_contact(
    supplier_id: uuid.UUID,
    payload: ContactIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    contact = suppliers.add_contact(
        session,
        actor=actor,
        supplier_id=supplier_id,
        name=payload.name,
        email=payload.email,
        phone=payload.phone,
        role_title=payload.role_title,
        is_primary=payload.is_primary,
    )
    return serializers.contact_dict(contact)


@router.post("/{supplier_id}/evidence", status_code=201)
def add_evidence(
    supplier_id: uuid.UUID,
    payload: EvidenceIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    evidence = suppliers.record_evidence(
        session,
        actor=actor,
        supplier_id=supplier_id,
        evidence_type=EvidenceType(payload.evidence_type),
        observed_value=payload.observed_value,
        source_uri=payload.source_uri,
        document_id=payload.document_id,
        verified_status=VerifiedStatus(payload.verified_status),
        confidence=payload.confidence,
        valid_until=payload.valid_until,
    )
    return serializers.evidence_dict(evidence)


@router.post("/{supplier_id}/bank-details")
def set_bank_details(
    supplier_id: uuid.UUID,
    payload: BankDetailsIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    supplier = suppliers.update_bank_details(
        session,
        actor=actor,
        supplier_id=supplier_id,
        bank_account_number=payload.account_number,
    )
    # The raw account number is never returned or stored.
    return serializers.supplier_dict(supplier)

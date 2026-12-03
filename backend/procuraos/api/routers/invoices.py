"""Invoice ingestion, matching, decisions and posting."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from ...core.config import get_settings
from ...core.errors import UploadTooLarge
from ...core.permissions import Actor
from ...core.state_machines import ApprovalDecision
from ...modules.invoices import service as invoices
from ...modules.ledger import posting
from .. import serializers
from ..deps import current_actor, db_session
from ..schemas import DecisionIn, InvoiceIn, LedgerPostIn

router = APIRouter(prefix="/invoices", tags=["invoices"])


@router.post("", status_code=201)
def register_invoice(
    payload: InvoiceIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    invoice = invoices.register_invoice(
        session,
        actor=actor,
        supplier_id=payload.supplier_id,
        invoice_number=payload.invoice_number,
        invoice_date=payload.invoice_date,
        currency=payload.currency,
        lines=[line.model_dump() for line in payload.lines],
        subtotal=payload.subtotal,
        tax_total=payload.tax_total,
        total=payload.total,
        due_date=payload.due_date,
        purchase_order_id=payload.purchase_order_id,
        document_id=payload.document_id,
        sha256=payload.sha256,
        bank_account_number=payload.bank_account_number,
        extraction_confidence=payload.extraction_confidence,
    )
    return serializers.invoice_dict(invoice)


@router.post("/upload", status_code=201)
async def upload_invoice(
    supplier_id: uuid.UUID = Form(...),
    purchase_order_id: uuid.UUID | None = Form(default=None),
    file: UploadFile = File(...),
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    settings = get_settings()
    data = await file.read()
    if len(data) > settings.max_upload_bytes:
        raise UploadTooLarge("invoice document exceeds the configured upload limit")
    invoice = invoices.upload_invoice_document(
        session,
        actor=actor,
        supplier_id=supplier_id,
        filename=file.filename or "invoice",
        data=data,
        purchase_order_id=purchase_order_id,
    )
    return serializers.invoice_dict(invoice)


@router.get("")
def list_invoices(
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    rows = invoices.list_invoices(session, actor=actor)
    return {"invoices": [serializers.invoice_dict(i) for i in rows]}


@router.get("/{invoice_id}")
def get_invoice(
    invoice_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    return serializers.invoice_dict(
        invoices.get_invoice(session, actor=actor, invoice_id=invoice_id)
    )


@router.post("/{invoice_id}/match")
def match_invoice(
    invoice_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    match = invoices.run_match(session, actor=actor, invoice_id=invoice_id)
    invoice = invoices.get_invoice(session, actor=actor, invoice_id=invoice_id)
    return {
        "match": serializers.match_dict(match),
        "invoice": serializers.invoice_dict(invoice),
    }


@router.post("/{invoice_id}/decision")
def decide_invoice(
    invoice_id: uuid.UUID,
    payload: DecisionIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    invoice = invoices.decide_invoice(
        session,
        actor=actor,
        invoice_id=invoice_id,
        decision=ApprovalDecision(payload.decision),
        reason=payload.reason,
        expected_version=payload.expected_version,
    )
    return serializers.invoice_dict(invoice)


@router.post("/{invoice_id}/post")
def post_invoice(
    invoice_id: uuid.UUID,
    payload: LedgerPostIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    entries = posting.post_invoice(
        session,
        actor=actor,
        invoice_id=invoice_id,
        expense_account=payload.expense_account,
        tax_account=payload.tax_account,
        payable_account=payload.payable_account,
    )
    return {"posting_reference": entries[0].posting_reference, "entries": [
        serializers.ledger_entry_dict(entry) for entry in entries
    ]}

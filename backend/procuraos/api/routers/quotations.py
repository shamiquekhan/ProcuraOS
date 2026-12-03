"""Quotes and quote document uploads."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from ...core.config import get_settings
from ...core.errors import UploadTooLarge
from ...core.permissions import Actor
from ...modules.quotations import service as quotations
from .. import serializers
from ..deps import current_actor, db_session
from ..schemas import QuoteIn, QuoteReviewIn

router = APIRouter(tags=["quotations"])


@router.post("/rfqs/{rfq_id}/quotes", status_code=201)
def register_quote(
    rfq_id: uuid.UUID,
    payload: QuoteIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    quote = quotations.register_quote(
        session,
        actor=actor,
        rfq_id=rfq_id,
        supplier_id=payload.supplier_id,
        currency=payload.currency,
        lines=[line.model_dump() for line in payload.lines],
        quote_number=payload.quote_number,
        quote_date=payload.quote_date,
        valid_until=payload.valid_until,
        payment_terms=payload.payment_terms,
        incoterm=payload.incoterm,
        delivery_days=payload.delivery_days,
        warranty_months=payload.warranty_months,
        costs=[cost.model_dump() for cost in payload.costs],
        document_id=payload.document_id,
        extraction_confidence=payload.extraction_confidence,
    )
    return serializers.quote_dict(session, quote)


@router.post("/rfqs/{rfq_id}/quotes/upload", status_code=201)
async def upload_quote(
    rfq_id: uuid.UUID,
    supplier_id: uuid.UUID = Form(...),
    file: UploadFile = File(...),
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    settings = get_settings()
    data = await file.read()
    if len(data) > settings.max_upload_bytes:
        raise UploadTooLarge("quote document exceeds the configured upload limit")
    quote = quotations.upload_quote_document(
        session,
        actor=actor,
        rfq_id=rfq_id,
        supplier_id=supplier_id,
        filename=file.filename or "quote",
        data=data,
    )
    return serializers.quote_dict(session, quote)


@router.get("/rfqs/{rfq_id}/quotes")
def list_quotes(
    rfq_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    rows = quotations.list_quotes(session, actor=actor, rfq_id=rfq_id)
    return {"quotes": [serializers.quote_dict(session, q) for q in rows]}


@router.get("/quotes/{quote_id}")
def get_quote(
    quote_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    return serializers.quote_dict(
        session, quotations.get_quote(session, actor=actor, quote_id=quote_id)
    )


@router.post("/quotes/{quote_id}/validate")
def validate_quote(
    quote_id: uuid.UUID,
    payload: QuoteReviewIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    quote = quotations.validate_quote(
        session, actor=actor, quote_id=quote_id, notes=payload.notes
    )
    return serializers.quote_dict(session, quote)

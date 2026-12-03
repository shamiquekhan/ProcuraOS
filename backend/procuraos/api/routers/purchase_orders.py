"""Purchase orders and goods receipts."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ...core.permissions import Actor
from ...modules.purchase_orders import service as orders
from .. import serializers
from ..deps import current_actor, db_session
from ..schemas import PurchaseOrderIn, ReceiptIn

router = APIRouter(prefix="/purchase-orders", tags=["purchase-orders"])


@router.post("", status_code=201)
def create_purchase_order(
    payload: PurchaseOrderIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    po = orders.create_purchase_order(session, actor=actor, award_id=payload.award_id)
    return serializers.po_dict(po)


@router.get("")
def list_purchase_orders(
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    rows = orders.list_pos(session, actor=actor)
    return {"purchase_orders": [serializers.po_dict(po) for po in rows]}


@router.get("/{po_id}")
def get_purchase_order(
    po_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    po = orders.get_po(session, actor=actor, po_id=po_id)
    data = serializers.po_dict(po)
    data["receipts"] = [serializers.receipt_dict(r) for r in po.receipts]
    return data


@router.post("/{po_id}/issue")
def issue_purchase_order(
    po_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    return serializers.po_dict(
        orders.issue_purchase_order(session, actor=actor, po_id=po_id)
    )


@router.post("/{po_id}/receipts", status_code=201)
def record_receipt(
    po_id: uuid.UUID,
    payload: ReceiptIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    receipt = orders.record_receipt(
        session,
        actor=actor,
        po_id=po_id,
        lines=[line.model_dump() for line in payload.lines],
        received_at=payload.received_at,
        location=payload.location,
        condition_notes=payload.condition_notes,
        delivery_note_document_id=payload.delivery_note_document_id,
        allow_over_receipt=payload.allow_over_receipt,
    )
    return serializers.receipt_dict(receipt)

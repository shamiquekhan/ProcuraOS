"""Supplier discovery and RFQs."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...core.permissions import Actor
from ...modules.sourcing import service as sourcing
from .. import serializers
from ..deps import current_actor, db_session
from ..schemas import RFQIn

router = APIRouter(tags=["sourcing"])


@router.post("/requests/{request_id}/discover")
def discover(
    request_id: uuid.UUID,
    limit: int = Query(default=25, ge=1, le=200),
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    return sourcing.discover_suppliers(
        session, actor=actor, request_id=request_id, limit=limit
    )


@router.post("/rfqs", status_code=201)
def create_rfq(
    payload: RFQIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    rfq = sourcing.create_rfq(
        session,
        actor=actor,
        request_id=payload.request_id,
        supplier_ids=payload.supplier_ids,
        response_deadline=payload.response_deadline,
        required_documents=payload.required_documents,
    )
    return serializers.rfq_dict(session, rfq)


@router.get("/rfqs")
def list_rfqs(
    request_id: uuid.UUID | None = Query(default=None),
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    rows = sourcing.list_rfqs(session, actor=actor, request_id=request_id)
    return {"rfqs": [serializers.rfq_dict(session, r) for r in rows]}


@router.get("/rfqs/{rfq_id}")
def get_rfq(
    rfq_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    return serializers.rfq_dict(
        session, sourcing.get_rfq(session, actor=actor, rfq_id=rfq_id)
    )


@router.post("/rfqs/{rfq_id}/open")
def open_rfq(
    rfq_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    return serializers.rfq_dict(
        session, sourcing.open_rfq(session, actor=actor, rfq_id=rfq_id)
    )


@router.post("/rfqs/{rfq_id}/close")
def close_rfq(
    rfq_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    return serializers.rfq_dict(
        session, sourcing.close_rfq(session, actor=actor, rfq_id=rfq_id)
    )


@router.get("/policies")
def list_policies(
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    rows = sourcing.list_policies(session, actor=actor)
    return {"policies": [serializers.policy_dict(p) for p in rows]}

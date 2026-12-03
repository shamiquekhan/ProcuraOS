"""Purchase requests."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...core.permissions import Actor
from ...core.state_machines import ApprovalDecision, RequestStatus
from ...modules.requisitions import service as requests
from .. import serializers
from ..deps import current_actor, db_session
from ..schemas import DecisionIn, RequestIn

router = APIRouter(prefix="/requests", tags=["requests"])


@router.post("", status_code=201)
def create_request(
    payload: RequestIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    request = requests.create_request(
        session,
        actor=actor,
        title=payload.title,
        currency=payload.currency,
        lines=[line.model_dump() for line in payload.lines],
        justification=payload.justification,
        department=payload.department,
        cost_center=payload.cost_center,
        required_by=payload.required_by,
        delivery_location=payload.delivery_location,
        total_estimate=payload.total_estimate,
    )
    return serializers.request_dict(request)


@router.get("")
def list_requests(
    status: RequestStatus | None = Query(default=None),
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    rows = requests.list_requests(session, actor=actor, status=status)
    return {"requests": [serializers.request_dict(r) for r in rows]}


@router.get("/{request_id}")
def get_request(
    request_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    return serializers.request_dict(
        requests.get_request(session, actor=actor, request_id=request_id)
    )


@router.post("/{request_id}/submit")
def submit_request(
    request_id: uuid.UUID,
    expected_version: int | None = Query(default=None),
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    request = requests.submit_request(
        session, actor=actor, request_id=request_id, expected_version=expected_version
    )
    return serializers.request_dict(request)


@router.post("/{request_id}/decision")
def decide_request(
    request_id: uuid.UUID,
    payload: DecisionIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    request = requests.decide_request(
        session,
        actor=actor,
        request_id=request_id,
        decision=ApprovalDecision(payload.decision),
        reason=payload.reason,
        expected_version=payload.expected_version,
    )
    return serializers.request_dict(request)

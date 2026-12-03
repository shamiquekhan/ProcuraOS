"""Read-only audit trail."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.permissions import Actor, Perm
from ...modules.invoices.models import AuditEvent
from .. import serializers
from ..deps import current_actor, db_session

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
def list_events(
    object_type: str | None = Query(default=None, max_length=48),
    object_id: uuid.UUID | None = Query(default=None),
    action: str | None = Query(default=None, max_length=80),
    limit: int = Query(default=100, ge=1, le=500),
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    actor.require(Perm.AUDIT_READ)
    stmt = select(AuditEvent).where(
        AuditEvent.organization_id == actor.organization_id
    )
    if object_type is not None:
        stmt = stmt.where(AuditEvent.object_type == object_type)
    if object_id is not None:
        stmt = stmt.where(AuditEvent.object_id == object_id)
    if action is not None:
        stmt = stmt.where(AuditEvent.action == action)
    rows = list(session.scalars(stmt.order_by(AuditEvent.occurred_at.desc()).limit(limit)))
    return {"events": [serializers.audit_event_dict(e) for e in rows]}

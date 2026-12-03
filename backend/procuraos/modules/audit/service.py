"""Audit trail.

Append-only by construction: there is no update or delete function, and the API
exposes read-only access. Each event stores state hashes rather than full
payloads so the log itself does not become a second copy of sensitive data.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from ...core.permissions import Actor
from ..invoices.models import AuditEvent


def _hash(payload: Any) -> str | None:
    if payload is None:
        return None
    if hasattr(payload, "__dict__"):
        payload = {
            k: v
            for k, v in vars(payload).items()
            if not k.startswith("_") and k not in ("metadata",)
        }
    try:
        encoded = json.dumps(payload, default=str, sort_keys=True)
    except TypeError:
        return None
    return hashlib.sha256(encoded.encode()).hexdigest()


def record(
    session: Session,
    *,
    actor: Actor | None,
    action: str,
    object_type: str,
    object_id: uuid.UUID | None,
    organization_id: uuid.UUID,
    before: Any = None,
    after: Any = None,
    before_version: int | None = None,
    after_version: int | None = None,
    request_id: str | None = None,
    metadata: dict | None = None,
) -> AuditEvent:
    event = AuditEvent(
        organization_id=organization_id,
        actor_id=actor.user_id if actor else None,
        actor_email=actor.email if actor else None,
        action=action,
        object_type=object_type,
        object_id=object_id,
        before_hash=_hash(before),
        after_hash=_hash(after),
        before_version=before_version,
        after_version=after_version,
        request_id=request_id,
        metadata_json=metadata or {},
        occurred_at=datetime.now(UTC),
    )
    session.add(event)
    return event

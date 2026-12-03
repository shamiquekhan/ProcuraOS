"""Tenant-scoped queries.

Every read of a business object goes through :func:`get_scoped`. It is a single
choke point: if a query forgets ``organization_id``, the object is treated as
not existing rather than leaking across tenants.
"""

from __future__ import annotations

import uuid
from typing import TypeVar

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.errors import NotFound

T = TypeVar("T")


def get_scoped(
    session: Session,
    model: type[T],
    object_id: uuid.UUID,
    organization_id: uuid.UUID,
    *,
    label: str | None = None,
) -> T:
    obj = session.scalar(
        select(model).where(
            model.id == object_id,  # type: ignore[attr-defined]
            model.organization_id == organization_id,  # type: ignore[attr-defined]
        )
    )
    if obj is None:
        raise NotFound(f"{label or model.__name__} not found")
    return obj


def scoped_select(model: type[T], organization_id: uuid.UUID):
    return select(model).where(model.organization_id == organization_id)  # type: ignore[attr-defined]

"""SQLAlchemy base, mixins and shared column types.

Conventions enforced here:

* UUID primary keys, generated application-side so SQLite and PostgreSQL agree.
* UTC timestamps only.
* ``organization_id`` on every business table.
* Optimistic concurrency through an integer ``version`` column.
* Money is stored as ``Numeric(18, 6)`` plus an ISO currency code; the domain
  layer quantizes to the currency's minor unit.
* Enums are stored as their string values, not Python enum names, so a rename
  in Python does not silently rewrite the database.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, Numeric, String, TypeDecorator
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


class UTCDateTime(TypeDecorator):
    """Store timezone-aware UTC, return timezone-aware UTC.

    SQLite drops tzinfo; this decorator re-attaches it on read so comparison
    code never mixes naive and aware datetimes.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime passed to UTCDateTime; use utcnow()")
        return value.astimezone(UTC)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


class MoneyColumn(TypeDecorator):
    """Fixed-precision decimal. Never float."""

    impl = Numeric(18, 6)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if isinstance(value, Decimal):
            return value
        raise TypeError(f"MoneyColumn requires Decimal, got {type(value).__name__}")


class JSONType(TypeDecorator):
    """Portable JSON. SQLite stores TEXT, PostgreSQL stores JSONB."""

    impl = JSON().with_variant(JSONB(), "postgresql")
    cache_ok = True


class Base(DeclarativeBase):
    pass


class UUIDPrimaryKey:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=new_uuid)


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )


class Versioned:
    """Optimistic concurrency token. Bumped on every mutating write."""

    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class OrgScoped:
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )


class StrEnumColumn(TypeDecorator):
    """Persist a StrEnum by value."""

    impl = String(48)
    cache_ok = True

    def __init__(self, enum_cls, **kw):
        self.enum_cls = enum_cls
        super().__init__(length=48, **kw)

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return self.enum_cls(value).value

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return self.enum_cls(value)

"""Purchase request (requisition) models."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ...core.state_machines import RequestStatus
from ...db.base import (
    JSONType,
    Base,
    MoneyColumn,
    OrgScoped,
    StrEnumColumn,
    Timestamped,
    UUIDPrimaryKey,
    Versioned,
)


def _new_request_number() -> str:
    return f"PR-{uuid.uuid4().hex[:10].upper()}"


class PurchaseRequest(Base, UUIDPrimaryKey, OrgScoped, Timestamped, Versioned):
    __tablename__ = "purchase_requests"
    __table_args__ = (
        UniqueConstraint("organization_id", "request_number", name="uq_request_number_per_org"),
        Index("ix_requests_org_status", "organization_id", "status"),
    )

    request_number: Mapped[str] = mapped_column(String(32), default=_new_request_number, nullable=False)
    requester_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    justification: Mapped[str | None] = mapped_column(String(4000), nullable=True)
    department: Mapped[str | None] = mapped_column(String(120), nullable=True)
    cost_center: Mapped[str | None] = mapped_column(String(120), nullable=True)

    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    required_by: Mapped[date | None] = mapped_column(Date, nullable=True)
    delivery_location: Mapped[str | None] = mapped_column(String(300), nullable=True)
    total_estimate: Mapped[Decimal | None] = mapped_column(MoneyColumn, nullable=True)

    status: Mapped[RequestStatus] = mapped_column(
        StrEnumColumn(RequestStatus), default=RequestStatus.DRAFT, nullable=False
    )
    submitted_at: Mapped[datetime | None] = mapped_column(nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(nullable=True)

    lines: Mapped[list[RequestLine]] = relationship(
        back_populates="request", cascade="all, delete-orphan", order_by="RequestLine.position"
    )


class RequestLine(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    __tablename__ = "request_lines"
    __table_args__ = (
        UniqueConstraint("request_id", "position", name="uq_request_line_position"),
    )

    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("purchase_requests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(default=0, nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    specification: Mapped[str | None] = mapped_column(String(4000), nullable=True)
    quantity: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    unit: Mapped[str] = mapped_column(String(32), default="pcs", nullable=False)
    category: Mapped[str | None] = mapped_column(String(120), nullable=True)

    # Mandatory requirements, evaluated as hard filters during sourcing.
    mandatory_requirements: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    preferred_attributes: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    target_unit_price: Mapped[Decimal | None] = mapped_column(MoneyColumn, nullable=True)

    request: Mapped[PurchaseRequest] = relationship(back_populates="lines")

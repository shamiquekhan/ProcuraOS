"""RFQ and supplier invitation models."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ...core.state_machines import RFQStatus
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


class RFQSupplierStatus(StrEnum):
    INVITED = "INVITED"
    DECLINED = "DECLINED"
    QUOTED = "QUOTED"
    NO_RESPONSE = "NO_RESPONSE"
    WITHDRAWN = "WITHDRAWN"


class RFQ(Base, UUIDPrimaryKey, OrgScoped, Timestamped, Versioned):
    __tablename__ = "rfqs"
    __table_args__ = (
        UniqueConstraint("organization_id", "rfq_number", name="uq_rfq_number_per_org"),
        Index("ix_rfqs_org_status", "organization_id", "status"),
    )

    rfq_number: Mapped[str] = mapped_column(
        String(32), default=lambda: f"RFQ-{uuid.uuid4().hex[:10].upper()}", nullable=False
    )
    request_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("purchase_requests.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    # Frozen specification snapshot: later edits to the request must not change
    # what suppliers were asked to quote.
    specification_snapshot: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)

    response_deadline: Mapped[datetime] = mapped_column(nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    delivery_location: Mapped[str | None] = mapped_column(String(300), nullable=True)
    required_documents: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    evaluation_policy_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)

    status: Mapped[RFQStatus] = mapped_column(
        StrEnumColumn(RFQStatus), default=RFQStatus.DRAFT, nullable=False
    )

    invitations: Mapped[list[RFQSupplier]] = relationship(
        back_populates="rfq", cascade="all, delete-orphan"
    )


class RFQSupplier(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    __tablename__ = "rfq_suppliers"
    __table_args__ = (UniqueConstraint("rfq_id", "supplier_id", name="uq_rfq_supplier"),)

    rfq_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rfqs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[RFQSupplierStatus] = mapped_column(
        StrEnumColumn(RFQSupplierStatus), default=RFQSupplierStatus.INVITED, nullable=False
    )
    invited_at: Mapped[datetime] = mapped_column(nullable=False)
    responded_at: Mapped[datetime | None] = mapped_column(nullable=True)

    rfq: Mapped[RFQ] = relationship(back_populates="invitations")


class EvaluationPolicy(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    """Versioned, organisation-owned comparison policy.

    Persisted by version so a comparison run can always be reproduced.
    """

    __tablename__ = "evaluation_policies"
    __table_args__ = (
        UniqueConstraint("organization_id", "name", "version", name="uq_policy_version"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)

    # Weights must sum to 100; validated in the service layer.
    weights: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    thresholds: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    cost_model: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(nullable=True)

    max_lead_time_days: Mapped[int | None] = mapped_column(nullable=True)
    min_order_value: Mapped[Decimal | None] = mapped_column(MoneyColumn, nullable=True)

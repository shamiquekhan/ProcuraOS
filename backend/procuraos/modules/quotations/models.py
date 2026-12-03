"""Quote, quote line and additional cost models."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import Date, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ...core.state_machines import QuoteStatus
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


class CostType(StrEnum):
    FREIGHT = "FREIGHT"
    INSURANCE = "INSURANCE"
    DUTY = "DUTY"
    HANDLING = "HANDLING"
    INSTALLATION = "INSTALLATION"
    WARRANTY = "WARRANTY"
    TRAINING = "TRAINING"
    OTHER = "OTHER"


class Quote(Base, UUIDPrimaryKey, OrgScoped, Timestamped, Versioned):
    """One supplier's response to one RFQ, at one version.

    Versions are separate rows, not mutable edits: a comparison run references
    a specific quote version and must stay reproducible after a re-quote.
    """

    __tablename__ = "quotes"
    __table_args__ = (
        UniqueConstraint("rfq_id", "supplier_id", "version", name="uq_quote_version"),
        Index("ix_quotes_org_status", "organization_id", "status"),
    )

    rfq_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rfqs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )

    version: Mapped[int] = mapped_column(default=1, nullable=False)
    quote_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    quote_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)

    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    payment_terms: Mapped[str | None] = mapped_column(String(120), nullable=True)
    incoterm: Mapped[str | None] = mapped_column(String(16), nullable=True)

    delivery_days: Mapped[int | None] = mapped_column(nullable=True)
    warranty_months: Mapped[int | None] = mapped_column(nullable=True)

    status: Mapped[QuoteStatus] = mapped_column(
        StrEnumColumn(QuoteStatus), default=QuoteStatus.RECEIVED, nullable=False
    )
    extraction_confidence: Mapped[float | None] = mapped_column(nullable=True)
    review_notes: Mapped[str | None] = mapped_column(String(4000), nullable=True)

    lines: Mapped[list[QuoteLine]] = relationship(
        back_populates="quote", cascade="all, delete-orphan", order_by="QuoteLine.position"
    )
    costs: Mapped[list[QuoteCost]] = relationship(
        back_populates="quote", cascade="all, delete-orphan"
    )


class QuoteLine(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    __tablename__ = "quote_lines"
    __table_args__ = (
        UniqueConstraint("quote_id", "position", name="uq_quote_line_position"),
    )

    quote_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("quotes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    request_line_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("request_lines.id", ondelete="SET NULL"), nullable=True, index=True
    )
    position: Mapped[int] = mapped_column(default=0, nullable=False)

    item_code: Mapped[str | None] = mapped_column(String(120), nullable=True)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    unit: Mapped[str] = mapped_column(String(32), default="pcs", nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    tax_percent: Mapped[Decimal | None] = mapped_column(MoneyColumn, nullable=True)
    line_total: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)

    lead_time_days: Mapped[int | None] = mapped_column(nullable=True)
    meets_specification: Mapped[bool | None] = mapped_column(nullable=True)
    spec_notes: Mapped[str | None] = mapped_column(String(2000), nullable=True)

    # Provenance: where in the source document this line came from.
    provenance: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)

    quote: Mapped[Quote] = relationship(back_populates="lines")


class QuoteCost(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    """A non-line-item cost. Kept separate so TCO can include or exclude it."""

    __tablename__ = "quote_costs"

    quote_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("quotes.id", ondelete="CASCADE"), nullable=False, index=True
    )
    cost_type: Mapped[CostType] = mapped_column(StrEnumColumn(CostType), nullable=False)
    amount: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    is_recoverable: Mapped[bool] = mapped_column(default=False, nullable=False)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    provenance: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)

    quote: Mapped[Quote] = relationship(back_populates="costs")

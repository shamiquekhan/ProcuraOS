"""Comparison run, comparison result, award decision."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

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


class RunStatus(StrEnum):
    PENDING = "PENDING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class Eligibility(StrEnum):
    ELIGIBLE = "ELIGIBLE"
    INELIGIBLE = "INELIGIBLE"
    INCOMPLETE = "INCOMPLETE"


class ComparisonRun(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    """One evaluation of a frozen set of quote versions under one policy version."""

    __tablename__ = "comparison_runs"
    __table_args__ = (Index("ix_comparison_runs_rfq", "rfq_id", "created_at"),)

    rfq_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rfqs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    policy_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evaluation_policies.id", ondelete="RESTRICT"), nullable=False
    )
    policy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    policy_snapshot: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)

    # Exact quote versions evaluated, so the run can be recomputed.
    quote_version_snapshot: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)

    status: Mapped[RunStatus] = mapped_column(
        StrEnumColumn(RunStatus), default=RunStatus.PENDING, nullable=False
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    error: Mapped[str | None] = mapped_column(String(2000), nullable=True)

    results: Mapped[list[ComparisonResult]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class ComparisonResult(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    """Per-supplier outcome, including the ones that lost and why."""

    __tablename__ = "comparison_results"
    __table_args__ = (
        UniqueConstraint("comparison_run_id", "supplier_id", name="uq_result_per_supplier"),
    )

    comparison_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("comparison_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False
    )
    quote_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("quotes.id", ondelete="RESTRICT"), nullable=False
    )

    eligibility: Mapped[Eligibility] = mapped_column(
        StrEnumColumn(Eligibility), nullable=False
    )
    exclusions: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)

    # Cost breakdown, every component stored separately for auditability.
    quoted_subtotal: Mapped[Decimal | None] = mapped_column(MoneyColumn, nullable=True)
    delivered_cost: Mapped[Decimal | None] = mapped_column(MoneyColumn, nullable=True)
    financing_cost: Mapped[Decimal | None] = mapped_column(MoneyColumn, nullable=True)
    tco: Mapped[Decimal | None] = mapped_column(MoneyColumn, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    cost_breakdown: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)

    # Weighted score. Components are stored, never just the total.
    weighted_score: Mapped[Decimal | None] = mapped_column(MoneyColumn, nullable=True)
    score_components: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    rank: Mapped[int | None] = mapped_column(nullable=True)

    completeness: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)

    run: Mapped[ComparisonRun] = relationship(back_populates="results")


class AwardDecision(Base, UUIDPrimaryKey, OrgScoped, Timestamped, Versioned):
    """A proposal and its human decision, kept as one auditable record."""

    __tablename__ = "award_decisions"
    __table_args__ = (Index("ix_awards_rfq", "rfq_id"),)

    rfq_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("rfqs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    comparison_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("comparison_runs.id", ondelete="RESTRICT"), nullable=False
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False
    )
    quote_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("quotes.id", ondelete="RESTRICT"), nullable=False
    )

    proposed_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    rationale: Mapped[str] = mapped_column(String(4000), nullable=False)
    deviations: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)

    decision: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    approval_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)

"""Invoice, invoice line, match result, approval, ledger entry, audit event."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import Date, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ...core.state_machines import ApprovalDecision, InvoiceStatus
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


class MatchType(StrEnum):
    TWO_WAY = "TWO_WAY"
    THREE_WAY = "THREE_WAY"


class MatchOutcome(StrEnum):
    MATCHED = "MATCHED"
    EXCEPTION = "EXCEPTION"
    PENDING = "PENDING"


class Invoice(Base, UUIDPrimaryKey, OrgScoped, Timestamped, Versioned):
    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "supplier_id", "normalized_invoice_number",
            name="uq_invoice_number_per_supplier",
        ),
        UniqueConstraint("organization_id", "sha256", name="uq_invoice_content_per_org"),
        Index("ix_invoices_org_status", "organization_id", "status"),
    )

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="RESTRICT"), nullable=True, index=True
    )

    invoice_number: Mapped[str] = mapped_column(String(120), nullable=False)
    normalized_invoice_number: Mapped[str] = mapped_column(String(120), nullable=False)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)

    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    total: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)

    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    bank_account_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    status: Mapped[InvoiceStatus] = mapped_column(
        StrEnumColumn(InvoiceStatus), default=InvoiceStatus.UPLOADED, nullable=False
    )
    extraction_confidence: Mapped[float | None] = mapped_column(nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(nullable=True)

    lines: Mapped[list[InvoiceLine]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceLine.position"
    )
    matches: Mapped[list[MatchResult]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan"
    )


class InvoiceLine(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    __tablename__ = "invoice_lines"
    __table_args__ = (
        UniqueConstraint("invoice_id", "position", name="uq_invoice_line_position"),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    purchase_order_line_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("purchase_order_lines.id", ondelete="SET NULL"), nullable=True, index=True
    )
    position: Mapped[int] = mapped_column(default=0, nullable=False)

    description: Mapped[str] = mapped_column(String(500), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    tax_percent: Mapped[Decimal | None] = mapped_column(MoneyColumn, nullable=True)
    line_total: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    provenance: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)

    invoice: Mapped[Invoice] = relationship(back_populates="lines")


class MatchResult(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    __tablename__ = "match_results"

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True
    )
    purchase_order_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True
    )
    match_type: Mapped[MatchType] = mapped_column(StrEnumColumn(MatchType), nullable=False)
    outcome: Mapped[MatchOutcome] = mapped_column(StrEnumColumn(MatchOutcome), nullable=False)

    # One structured exception per finding: code, expected, actual, tolerance.
    variances: Mapped[list] = mapped_column(JSONType, default=list, nullable=False)
    summary: Mapped[str | None] = mapped_column(String(2000), nullable=True)

    invoice: Mapped[Invoice] = relationship(back_populates="matches")


class Approval(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    """A human decision bound to one immutable object version."""

    __tablename__ = "approvals"
    __table_args__ = (
        Index("ix_approvals_object", "object_type", "object_id"),
    )

    object_type: Mapped[str] = mapped_column(String(48), nullable=False)
    object_id: Mapped[uuid.UUID] = mapped_column(nullable=False)
    object_version: Mapped[int] = mapped_column(nullable=False)
    object_content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    policy_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    policy_version: Mapped[str | None] = mapped_column(String(32), nullable=True)

    approver_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    decision: Mapped[ApprovalDecision] = mapped_column(
        StrEnumColumn(ApprovalDecision), default=ApprovalDecision.PENDING, nullable=False
    )
    reason: Mapped[str] = mapped_column(String(2000), nullable=False, default="")
    decided_at: Mapped[datetime | None] = mapped_column(nullable=True)

    amount: Mapped[Decimal | None] = mapped_column(MoneyColumn, nullable=True)
    currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    is_valid: Mapped[bool] = mapped_column(default=True, nullable=False)
    invalidated_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)


class LedgerEntry(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    """Immutable posting. Idempotent on (invoice_id, posting_reference)."""

    __tablename__ = "ledger_entries"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "invoice_id", "posting_reference", "line_number",
            name="uq_ledger_idempotency",
        ),
        Index("ix_ledger_org_account", "organization_id", "account_code"),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("invoices.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    posting_reference: Mapped[str] = mapped_column(String(100), nullable=False)
    line_number: Mapped[int] = mapped_column(default=0, nullable=False)
    account_code: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)

    debit: Mapped[Decimal] = mapped_column(MoneyColumn, default=Decimal("0"), nullable=False)
    credit: Mapped[Decimal] = mapped_column(MoneyColumn, default=Decimal("0"), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)

    posted_at: Mapped[datetime] = mapped_column(nullable=False)
    posted_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    approval_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("approvals.id", ondelete="RESTRICT"), nullable=False
    )


class AuditEvent(Base, UUIDPrimaryKey, OrgScoped):
    """Append-only. No update or delete path exists in the application."""

    __tablename__ = "audit_events"
    __table_args__ = (
        Index("ix_audit_org_time", "organization_id", "occurred_at"),
        Index("ix_audit_object", "object_type", "object_id"),
    )

    actor_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    actor_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    object_type: Mapped[str] = mapped_column(String(48), nullable=False)
    object_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)

    before_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    after_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    before_version: Mapped[int | None] = mapped_column(nullable=True)
    after_version: Mapped[int | None] = mapped_column(nullable=True)

    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(nullable=False)

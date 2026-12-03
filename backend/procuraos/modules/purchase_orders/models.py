"""Purchase order and goods receipt models."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import Date, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ...core.state_machines import PurchaseOrderStatus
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


class PurchaseOrder(Base, UUIDPrimaryKey, OrgScoped, Timestamped, Versioned):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        UniqueConstraint("organization_id", "po_number", name="uq_po_number_per_org"),
        Index("ix_pos_org_status", "organization_id", "status"),
    )

    po_number: Mapped[str] = mapped_column(
        String(32), default=lambda: f"PO-{uuid.uuid4().hex[:10].upper()}", nullable=False
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("suppliers.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    award_decision_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("award_decisions.id", ondelete="RESTRICT"), nullable=False, unique=True
    )
    quote_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("quotes.id", ondelete="RESTRICT"), nullable=False
    )

    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    subtotal: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    shipping_total: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    grand_total: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)

    delivery_terms: Mapped[str | None] = mapped_column(String(500), nullable=True)
    payment_terms: Mapped[str | None] = mapped_column(String(120), nullable=True)
    expected_delivery: Mapped[date | None] = mapped_column(Date, nullable=True)

    # Frozen commercial snapshot. An issued PO never changes silently.
    terms_snapshot: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)

    status: Mapped[PurchaseOrderStatus] = mapped_column(
        StrEnumColumn(PurchaseOrderStatus), default=PurchaseOrderStatus.DRAFT, nullable=False
    )
    approved_at: Mapped[datetime | None] = mapped_column(nullable=True)
    issued_at: Mapped[datetime | None] = mapped_column(nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(nullable=True)

    lines: Mapped[list[PurchaseOrderLine]] = relationship(
        back_populates="purchase_order",
        cascade="all, delete-orphan",
        order_by="PurchaseOrderLine.position",
    )
    receipts: Mapped[list[GoodsReceipt]] = relationship(
        back_populates="purchase_order", cascade="all, delete-orphan"
    )


class PurchaseOrderLine(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    __tablename__ = "purchase_order_lines"
    __table_args__ = (
        UniqueConstraint("purchase_order_id", "position", name="uq_po_line_position"),
    )

    purchase_order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(default=0, nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), default="pcs", nullable=False)

    quantity_ordered: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    tax_percent: Mapped[Decimal | None] = mapped_column(MoneyColumn, nullable=True)
    line_total: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)

    purchase_order: Mapped[PurchaseOrder] = relationship(back_populates="lines")


class GoodsReceipt(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    __tablename__ = "goods_receipts"
    __table_args__ = (
        UniqueConstraint("organization_id", "receipt_number", name="uq_receipt_number"),
        Index("ix_receipts_po", "purchase_order_id", "received_at"),
    )

    receipt_number: Mapped[str] = mapped_column(
        String(32), default=lambda: f"GRN-{uuid.uuid4().hex[:10].upper()}", nullable=False
    )
    purchase_order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False, index=True
    )
    received_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    received_at: Mapped[datetime] = mapped_column(nullable=False)
    location: Mapped[str | None] = mapped_column(String(300), nullable=True)
    condition_notes: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    delivery_note_document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )

    lines: Mapped[list[GoodsReceiptLine]] = relationship(
        back_populates="receipt", cascade="all, delete-orphan"
    )
    purchase_order: Mapped[PurchaseOrder] = relationship(back_populates="receipts")


class GoodsReceiptLine(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    __tablename__ = "goods_receipt_lines"

    goods_receipt_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("goods_receipts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    purchase_order_line_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("purchase_order_lines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    quantity_received: Mapped[Decimal] = mapped_column(MoneyColumn, nullable=False)
    quantity_rejected: Mapped[Decimal] = mapped_column(
        MoneyColumn, default=Decimal("0"), nullable=False
    )
    rejection_reason: Mapped[str | None] = mapped_column(String(1000), nullable=True)

    receipt: Mapped[GoodsReceipt] = relationship(back_populates="lines")

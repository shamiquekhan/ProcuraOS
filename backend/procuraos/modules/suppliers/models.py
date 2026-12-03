"""Supplier directory models."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import Date, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ...db.base import (
    Base,
    MoneyColumn,
    OrgScoped,
    StrEnumColumn,
    Timestamped,
    UUIDPrimaryKey,
)


class SupplierStatus(StrEnum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    ARCHIVED = "ARCHIVED"


class RiskStatus(StrEnum):
    UNASSESSED = "UNASSESSED"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    BLOCKED = "BLOCKED"


class EvidenceType(StrEnum):
    CERTIFICATION = "CERTIFICATION"
    CAPACITY = "CAPACITY"
    LOCATION = "LOCATION"
    FINANCIAL = "FINANCIAL"
    INSURANCE = "INSURANCE"
    QUALITY = "QUALITY"
    DELIVERY_HISTORY = "DELIVERY_HISTORY"
    MANUAL_NOTE = "MANUAL_NOTE"


class VerifiedStatus(StrEnum):
    UNVERIFIED = "UNVERIFIED"
    SUPPLIER_STATED = "SUPPLIER_STATED"
    DOCUMENT_VERIFIED = "DOCUMENT_VERIFIED"
    INDEPENDENTLY_VERIFIED = "INDEPENDENTLY_VERIFIED"
    EXPIRED = "EXPIRED"


class Supplier(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    __tablename__ = "suppliers"
    __table_args__ = (
        UniqueConstraint(
            "organization_id", "normalized_tax_id", name="uq_supplier_tax_id_per_org"
        ),
        Index("ix_suppliers_org_name", "organization_id", "legal_name"),
    )

    legal_name: Mapped[str] = mapped_column(String(300), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_legal_name: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    tax_identifier: Mapped[str | None] = mapped_column(String(64), nullable=True)
    normalized_tax_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    country: Mapped[str | None] = mapped_column(String(2), nullable=True)
    region: Mapped[str | None] = mapped_column(String(120), nullable=True)
    city: Mapped[str | None] = mapped_column(String(120), nullable=True)

    status: Mapped[SupplierStatus] = mapped_column(
        StrEnumColumn(SupplierStatus), default=SupplierStatus.DRAFT, nullable=False
    )
    risk_status: Mapped[RiskStatus] = mapped_column(
        StrEnumColumn(RiskStatus), default=RiskStatus.UNASSESSED, nullable=False
    )

    # Delivery capability, in days. NULL means unknown, which is *not* zero.
    typical_lead_time_days: Mapped[int | None] = mapped_column(nullable=True)
    capacity_units: Mapped[int | None] = mapped_column(nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="USD", nullable=False)
    payment_terms: Mapped[str | None] = mapped_column(String(120), nullable=True)
    minimum_order_value: Mapped[Decimal | None] = mapped_column(MoneyColumn, nullable=True)

    # Bank details are never stored in plaintext; only a hash for change detection.
    bank_account_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    bank_verified_at: Mapped[date | None] = mapped_column(Date, nullable=True)

    notes: Mapped[str | None] = mapped_column(String(4000), nullable=True)

    contacts: Mapped[list[SupplierContact]] = relationship(
        back_populates="supplier", cascade="all, delete-orphan"
    )
    evidence: Mapped[list[SupplierEvidence]] = relationship(
        back_populates="supplier", cascade="all, delete-orphan"
    )


class SupplierContact(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    __tablename__ = "supplier_contacts"

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    role_title: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_primary: Mapped[bool] = mapped_column(default=False, nullable=False)

    supplier: Mapped[Supplier] = relationship(back_populates="contacts")


class SupplierEvidence(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    """One observable fact about a supplier, with its provenance.

    A recommendation is only defensible if every claim resolves to a row here.
    """

    __tablename__ = "supplier_evidence"
    __table_args__ = (
        Index("ix_supplier_evidence_supplier", "supplier_id", "evidence_type"),
    )

    supplier_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("suppliers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    evidence_type: Mapped[EvidenceType] = mapped_column(
        StrEnumColumn(EvidenceType), nullable=False
    )
    source_uri: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    document_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    observed_value: Mapped[str] = mapped_column(String(2000), nullable=False)
    verified_status: Mapped[VerifiedStatus] = mapped_column(
        StrEnumColumn(VerifiedStatus), default=VerifiedStatus.UNVERIFIED, nullable=False
    )
    confidence: Mapped[Decimal | None] = mapped_column(MoneyColumn, nullable=True)
    valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    recorded_by: Mapped[uuid.UUID | None] = mapped_column(nullable=True)

    supplier: Mapped[Supplier] = relationship(back_populates="evidence")

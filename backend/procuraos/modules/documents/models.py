"""Document storage metadata.

The bytes live in object storage. This row records identity, provenance and
integrity. Extracted representations are separate rows so the original is never
overwritten by a correction.
"""

from __future__ import annotations

import uuid
from enum import StrEnum

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ...db.base import JSONType, Base, OrgScoped, StrEnumColumn, Timestamped, UUIDPrimaryKey


class DocumentKind(StrEnum):
    QUOTE = "QUOTE"
    INVOICE = "INVOICE"
    SUPPLIER_CERTIFICATE = "SUPPLIER_CERTIFICATE"
    DELIVERY_NOTE = "DELIVERY_NOTE"
    RFQ_PACKAGE = "RFQ_PACKAGE"
    ATTACHMENT = "ATTACHMENT"


class ScanStatus(StrEnum):
    PENDING = "PENDING"
    CLEAN = "CLEAN"
    INFECTED = "INFECTED"
    UNSCANNED = "UNSCANNED"


class Document(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("organization_id", "sha256", name="uq_document_content_per_org"),
        Index("ix_documents_org_kind", "organization_id", "kind"),
    )

    kind: Mapped[DocumentKind] = mapped_column(StrEnumColumn(DocumentKind), nullable=False)
    object_key: Mapped[str] = mapped_column(String(500), nullable=False, unique=True)
    original_filename: Mapped[str] = mapped_column(String(500), nullable=False)
    media_type: Mapped[str] = mapped_column(String(120), nullable=False)
    size_bytes: Mapped[int] = mapped_column(nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    scan_status: Mapped[ScanStatus] = mapped_column(
        StrEnumColumn(ScanStatus), default=ScanStatus.UNSCANNED, nullable=False
    )
    uploaded_by: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )


class DocumentExtraction(Base, UUIDPrimaryKey, OrgScoped, Timestamped):
    """A text/structure extraction of a document, kept as an immutable version."""

    __tablename__ = "document_extractions"
    __table_args__ = (
        UniqueConstraint("document_id", "revision", name="uq_extraction_revision"),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True
    )
    revision: Mapped[int] = mapped_column(default=1, nullable=False)
    method: Mapped[str] = mapped_column(String(64), nullable=False)
    text: Mapped[str] = mapped_column(nullable=False)
    page_count: Mapped[int | None] = mapped_column(nullable=True)
    confidence: Mapped[float | None] = mapped_column(nullable=True)
    warnings: Mapped[dict] = mapped_column(JSONType, default=dict, nullable=False)

"""Aggregate model imports.

Importing this module registers every table on ``Base.metadata``. Alembic and
the test suite rely on it, so a new model must be added here to exist.
"""

from __future__ import annotations

from .db.base import Base
from .modules.comparison.models import AwardDecision, ComparisonResult, ComparisonRun
from .modules.documents.models import Document, DocumentExtraction
from .modules.identity.models import Membership, Organization, RefreshSession, User
from .modules.invoices.models import (
    Approval,
    AuditEvent,
    Invoice,
    InvoiceLine,
    LedgerEntry,
    MatchResult,
)
from .modules.purchase_orders.models import (
    GoodsReceipt,
    GoodsReceiptLine,
    PurchaseOrder,
    PurchaseOrderLine,
)
from .modules.quotations.models import Quote, QuoteCost, QuoteLine
from .modules.requisitions.models import PurchaseRequest, RequestLine
from .modules.sourcing.models import EvaluationPolicy, RFQ, RFQSupplier
from .modules.suppliers.models import (
    Supplier,
    SupplierContact,
    SupplierEvidence,
)

__all__ = [
    "Approval",
    "AuditEvent",
    "AwardDecision",
    "Base",
    "ComparisonResult",
    "ComparisonRun",
    "Document",
    "DocumentExtraction",
    "EvaluationPolicy",
    "GoodsReceipt",
    "GoodsReceiptLine",
    "Invoice",
    "InvoiceLine",
    "LedgerEntry",
    "MatchResult",
    "Membership",
    "Organization",
    "PurchaseOrder",
    "PurchaseOrderLine",
    "PurchaseRequest",
    "Quote",
    "QuoteCost",
    "QuoteLine",
    "RFQ",
    "RFQSupplier",
    "RefreshSession",
    "RequestLine",
    "Supplier",
    "SupplierContact",
    "SupplierEvidence",
    "User",
]

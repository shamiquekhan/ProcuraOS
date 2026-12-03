"""State machines.

Status is not a free-text column. Each domain object declares its legal
transitions here, and the service layer calls :func:`transition`. Anything not
listed raises :class:`InvalidTransition`.

The tests in ``tests/unit/test_state_machines.py`` assert that every declared
state is reachable and that no declared transition is a no-op.
"""

from __future__ import annotations

from enum import StrEnum
from typing import TypeVar

from .errors import InvalidTransition

E = TypeVar("E", bound=StrEnum)


class RequestStatus(StrEnum):
    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    IN_REVIEW = "IN_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    NEEDS_INFORMATION = "NEEDS_INFORMATION"
    SOURCING = "SOURCING"
    ORDERED = "ORDERED"
    CLOSED = "CLOSED"


class RFQStatus(StrEnum):
    DRAFT = "DRAFT"
    OPEN = "OPEN"
    CLOSED = "CLOSED"
    EVALUATION = "EVALUATION"
    AWARDED = "AWARDED"
    CANCELLED = "CANCELLED"


class QuoteStatus(StrEnum):
    RECEIVED = "RECEIVED"
    EXTRACTION_PENDING = "EXTRACTION_PENDING"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    VALIDATED = "VALIDATED"
    REJECTED = "REJECTED"


class PurchaseOrderStatus(StrEnum):
    DRAFT = "DRAFT"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    ISSUED = "ISSUED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    PARTIALLY_RECEIVED = "PARTIALLY_RECEIVED"
    FULLY_RECEIVED = "FULLY_RECEIVED"
    CLOSED = "CLOSED"
    REJECTED = "REJECTED"


class InvoiceStatus(StrEnum):
    UPLOADED = "UPLOADED"
    EXTRACTING = "EXTRACTING"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    MATCH_PENDING = "MATCH_PENDING"
    MATCHED = "MATCHED"
    EXCEPTION = "EXCEPTION"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    POSTED = "POSTED"
    REJECTED = "REJECTED"


class ApprovalDecision(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


REQUEST_TRANSITIONS: dict[RequestStatus, frozenset[RequestStatus]] = {
    RequestStatus.DRAFT: frozenset({RequestStatus.SUBMITTED}),
    RequestStatus.SUBMITTED: frozenset({RequestStatus.IN_REVIEW}),
    RequestStatus.IN_REVIEW: frozenset({
        RequestStatus.APPROVED, RequestStatus.REJECTED,
        RequestStatus.NEEDS_INFORMATION,
    }),
    RequestStatus.NEEDS_INFORMATION: frozenset({RequestStatus.SUBMITTED}),
    RequestStatus.APPROVED: frozenset({RequestStatus.SOURCING}),
    RequestStatus.SOURCING: frozenset({RequestStatus.ORDERED}),
    RequestStatus.ORDERED: frozenset({RequestStatus.CLOSED}),
    RequestStatus.REJECTED: frozenset(),
    RequestStatus.CLOSED: frozenset(),
}

RFQ_TRANSITIONS: dict[RFQStatus, frozenset[RFQStatus]] = {
    RFQStatus.DRAFT: frozenset({RFQStatus.OPEN, RFQStatus.CANCELLED}),
    RFQStatus.OPEN: frozenset({RFQStatus.CLOSED, RFQStatus.CANCELLED}),
    RFQStatus.CLOSED: frozenset({RFQStatus.EVALUATION, RFQStatus.CANCELLED}),
    RFQStatus.EVALUATION: frozenset({RFQStatus.AWARDED, RFQStatus.CANCELLED}),
    RFQStatus.AWARDED: frozenset(),
    RFQStatus.CANCELLED: frozenset(),
}

QUOTE_TRANSITIONS: dict[QuoteStatus, frozenset[QuoteStatus]] = {
    QuoteStatus.RECEIVED: frozenset({QuoteStatus.EXTRACTION_PENDING}),
    QuoteStatus.EXTRACTION_PENDING: frozenset({
        QuoteStatus.NEEDS_REVIEW, QuoteStatus.VALIDATED,
    }),
    QuoteStatus.NEEDS_REVIEW: frozenset({QuoteStatus.VALIDATED, QuoteStatus.REJECTED}),
    QuoteStatus.VALIDATED: frozenset({QuoteStatus.REJECTED}),
    QuoteStatus.REJECTED: frozenset(),
}

PO_TRANSITIONS: dict[PurchaseOrderStatus, frozenset[PurchaseOrderStatus]] = {
    PurchaseOrderStatus.DRAFT: frozenset({
        PurchaseOrderStatus.PENDING_APPROVAL, PurchaseOrderStatus.REJECTED,
    }),
    PurchaseOrderStatus.PENDING_APPROVAL: frozenset({
        PurchaseOrderStatus.APPROVED, PurchaseOrderStatus.REJECTED,
    }),
    PurchaseOrderStatus.APPROVED: frozenset({PurchaseOrderStatus.ISSUED}),
    PurchaseOrderStatus.ISSUED: frozenset({
        PurchaseOrderStatus.ACKNOWLEDGED,
        PurchaseOrderStatus.PARTIALLY_RECEIVED,
        PurchaseOrderStatus.FULLY_RECEIVED,
    }),
    PurchaseOrderStatus.ACKNOWLEDGED: frozenset({
        PurchaseOrderStatus.PARTIALLY_RECEIVED, PurchaseOrderStatus.FULLY_RECEIVED,
    }),
    PurchaseOrderStatus.PARTIALLY_RECEIVED: frozenset({
        PurchaseOrderStatus.PARTIALLY_RECEIVED,
        PurchaseOrderStatus.FULLY_RECEIVED,
    }),
    PurchaseOrderStatus.FULLY_RECEIVED: frozenset({PurchaseOrderStatus.CLOSED}),
    PurchaseOrderStatus.CLOSED: frozenset(),
    PurchaseOrderStatus.REJECTED: frozenset(),
}

INVOICE_TRANSITIONS: dict[InvoiceStatus, frozenset[InvoiceStatus]] = {
    InvoiceStatus.UPLOADED: frozenset({InvoiceStatus.EXTRACTING}),
    InvoiceStatus.EXTRACTING: frozenset({
        InvoiceStatus.NEEDS_REVIEW, InvoiceStatus.MATCH_PENDING,
    }),
    InvoiceStatus.NEEDS_REVIEW: frozenset({
        InvoiceStatus.MATCH_PENDING, InvoiceStatus.REJECTED,
    }),
    InvoiceStatus.MATCH_PENDING: frozenset({
        InvoiceStatus.MATCHED, InvoiceStatus.EXCEPTION,
    }),
    InvoiceStatus.MATCHED: frozenset({
        InvoiceStatus.PENDING_APPROVAL, InvoiceStatus.EXCEPTION,
    }),
    InvoiceStatus.EXCEPTION: frozenset({
        InvoiceStatus.MATCH_PENDING, InvoiceStatus.PENDING_APPROVAL,
        InvoiceStatus.REJECTED,
    }),
    InvoiceStatus.PENDING_APPROVAL: frozenset({
        InvoiceStatus.APPROVED, InvoiceStatus.REJECTED,
    }),
    InvoiceStatus.APPROVED: frozenset({InvoiceStatus.POSTED}),
    InvoiceStatus.POSTED: frozenset(),
    InvoiceStatus.REJECTED: frozenset(),
}


def can_transition(table: dict[E, frozenset[E]], current: E, target: E) -> bool:
    return target in table.get(current, frozenset())


def transition(
    table: dict[E, frozenset[E]],
    current: E,
    target: E,
    *,
    object_label: str = "object",
) -> E:
    if current == target:
        raise InvalidTransition(
            f"{object_label} is already in state {current.value}"
        )
    if not can_transition(table, current, target):
        allowed = sorted(s.value for s in table.get(current, frozenset()))
        raise InvalidTransition(
            f"{object_label} cannot move {current.value} -> {target.value}; "
            f"allowed: {allowed or 'none (terminal state)'}"
        )
    return target

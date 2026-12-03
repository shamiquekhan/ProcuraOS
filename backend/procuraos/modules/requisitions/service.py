"""Purchase request lifecycle."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.errors import Conflict, PermissionDenied, ValidationFailed, VersionMismatch
from ...core.money import Money
from ...core.permissions import Actor, Perm
from ...core.state_machines import (
    REQUEST_TRANSITIONS,
    ApprovalDecision,
    RequestStatus,
    transition,
)
from ...db.scoping import get_scoped, scoped_select
from ..audit import service as audit
from ..invoices.models import Approval
from .models import PurchaseRequest, RequestLine


def create_request(
    session: Session,
    *,
    actor: Actor,
    title: str,
    currency: str,
    lines: list[dict],
    justification: str | None = None,
    department: str | None = None,
    cost_center: str | None = None,
    required_by=None,
    delivery_location: str | None = None,
    total_estimate: Decimal | None = None,
) -> PurchaseRequest:
    actor.require(Perm.REQUEST_CREATE)
    if not title.strip():
        raise ValidationFailed("title is required")
    if not lines:
        raise ValidationFailed("a purchase request needs at least one line")

    request = PurchaseRequest(
        organization_id=actor.organization_id,
        requester_id=actor.user_id,
        title=title.strip(),
        justification=justification,
        department=department,
        cost_center=cost_center,
        currency=currency.upper(),
        required_by=required_by,
        delivery_location=delivery_location,
        total_estimate=total_estimate,
        status=RequestStatus.DRAFT,
    )
    session.add(request)
    session.flush()

    for position, raw in enumerate(lines):
        quantity = Decimal(str(raw["quantity"]))
        if quantity <= 0:
            raise ValidationFailed(f"line {position + 1}: quantity must be positive")
        session.add(
            RequestLine(
                organization_id=actor.organization_id,
                request_id=request.id,
                position=position,
                description=raw["description"].strip(),
                specification=raw.get("specification"),
                quantity=quantity,
                unit=raw.get("unit", "pcs"),
                category=raw.get("category"),
                mandatory_requirements=raw.get("mandatory_requirements", []),
                preferred_attributes=raw.get("preferred_attributes", {}),
                target_unit_price=raw.get("target_unit_price"),
            )
        )
    session.flush()
    session.refresh(request)

    audit.record(
        session,
        actor=actor,
        action="request.created",
        object_type="PurchaseRequest",
        object_id=request.id,
        organization_id=actor.organization_id,
        after={"title": request.title, "status": request.status.value},
        after_version=1,
    )
    return request


def submit_request(
    session: Session, *, actor: Actor, request_id: uuid.UUID, expected_version: int | None = None
) -> PurchaseRequest:
    actor.require(Perm.REQUEST_SUBMIT)
    request = get_scoped(session, PurchaseRequest, request_id, actor.organization_id, label="request")
    if request.requester_id != actor.user_id and not actor.is_admin():
        raise PermissionDenied("only the requester can submit this request")
    if expected_version is not None and request.version != expected_version:
        raise VersionMismatch(
            f"request is at version {request.version}, not {expected_version}"
        )

    transition(REQUEST_TRANSITIONS, request.status, RequestStatus.SUBMITTED, object_label="request")
    request.status = RequestStatus.SUBMITTED
    request.submitted_at = datetime.now(UTC)
    # Submission enters review immediately; there is no separate manual gate.
    transition(REQUEST_TRANSITIONS, request.status, RequestStatus.IN_REVIEW, object_label="request")
    request.status = RequestStatus.IN_REVIEW
    request.version += 1
    session.flush()

    audit.record(
        session,
        actor=actor,
        action="request.submitted",
        object_type="PurchaseRequest",
        object_id=request.id,
        organization_id=actor.organization_id,
        after={"status": request.status.value},
        before_version=request.version - 1,
        after_version=request.version,
    )
    return request


def decide_request(
    session: Session,
    *,
    actor: Actor,
    request_id: uuid.UUID,
    decision: ApprovalDecision,
    reason: str,
    expected_version: int | None = None,
) -> PurchaseRequest:
    actor.require(Perm.REQUEST_DECIDE)
    request = get_scoped(session, PurchaseRequest, request_id, actor.organization_id, label="request")
    if expected_version is not None and request.version != expected_version:
        raise VersionMismatch(f"request is at version {request.version}, not {expected_version}")
    if decision is ApprovalDecision.PENDING:
        raise ValidationFailed("decision must be APPROVED or REJECTED")
    if not reason.strip():
        raise ValidationFailed("a decision reason is required")

    actor.assert_not_self(request.requester_id, action="approve")

    target = (
        RequestStatus.APPROVED if decision is ApprovalDecision.APPROVED else RequestStatus.REJECTED
    )
    transition(REQUEST_TRANSITIONS, request.status, target, object_label="request")

    approval = Approval(
        organization_id=actor.organization_id,
        object_type="PurchaseRequest",
        object_id=request.id,
        object_version=request.version,
        approver_id=actor.user_id,
        decision=decision,
        reason=reason.strip(),
        decided_at=datetime.now(UTC),
    )
    session.add(approval)

    before_version = request.version
    request.status = target
    if decision is ApprovalDecision.APPROVED:
        request.approved_at = datetime.now(UTC)
    request.version += 1
    session.flush()

    audit.record(
        session,
        actor=actor,
        action=f"request.{decision.value.lower()}",
        object_type="PurchaseRequest",
        object_id=request.id,
        organization_id=actor.organization_id,
        before={"status": RequestStatus.IN_REVIEW.value},
        after={"status": target.value, "approval_id": str(approval.id)},
        before_version=before_version,
        after_version=request.version,
        metadata={"reason": reason.strip()},
    )
    return request


def list_requests(
    session: Session, *, actor: Actor, status: RequestStatus | None = None
) -> list[PurchaseRequest]:
    actor.require(Perm.REQUEST_READ)
    stmt = scoped_select(PurchaseRequest, actor.organization_id).order_by(
        PurchaseRequest.created_at.desc()
    )
    if status is not None:
        stmt = stmt.where(PurchaseRequest.status == status)
    return list(session.scalars(stmt))


def assert_approved(request: PurchaseRequest) -> None:
    if request.status not in (RequestStatus.APPROVED, RequestStatus.SOURCING, RequestStatus.ORDERED):
        raise Conflict(
            f"request must be approved before sourcing; current status is {request.status.value}"
        )


def get_request(session: Session, *, actor: Actor, request_id: uuid.UUID) -> PurchaseRequest:
    actor.require(Perm.REQUEST_READ)
    return get_scoped(session, PurchaseRequest, request_id, actor.organization_id, label="request")

"""Award proposal and the human decision that authorises it.

An award is never inferred from a ranking. Someone proposes a supplier against
a completed comparison run, and a different person approves or rejects that
proposal. The decision is an :class:`Approval` bound to the award's version.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.errors import Conflict, PermissionDenied, ValidationFailed, VersionMismatch
from ...core.permissions import Actor, Perm
from ...core.state_machines import (
    RFQ_TRANSITIONS,
    ApprovalDecision,
    RFQStatus,
    transition,
)
from ...db.scoping import get_scoped
from ..audit import service as audit
from ..invoices.models import Approval
from ..quotations.models import Quote
from ..sourcing.models import RFQ
from ..suppliers.models import Supplier
from .models import AwardDecision, ComparisonResult, ComparisonRun, Eligibility, RunStatus


def propose_award(
    session: Session,
    *,
    actor: Actor,
    run_id: uuid.UUID,
    supplier_id: uuid.UUID,
    rationale: str,
    deviations: list[str] | None = None,
) -> AwardDecision:
    actor.require(Perm.AWARD_PROPOSE)
    run = get_scoped(session, ComparisonRun, run_id, actor.organization_id, label="comparison run")
    if run.status is not RunStatus.COMPLETED:
        raise Conflict("an award can only be proposed from a completed comparison run")
    if not rationale.strip():
        raise ValidationFailed("an award proposal needs a rationale")

    rfq = get_scoped(session, RFQ, run.rfq_id, actor.organization_id, label="RFQ")
    if rfq.status is RFQStatus.AWARDED:
        raise Conflict("this RFQ has already been awarded")

    existing = session.scalar(
        select(AwardDecision).where(
            AwardDecision.organization_id == actor.organization_id,
            AwardDecision.rfq_id == rfq.id,
            AwardDecision.decision == "PENDING",
        )
    )
    if existing is not None:
        raise Conflict("this RFQ already has a pending award proposal")

    result = session.scalar(
        select(ComparisonResult).where(
            ComparisonResult.comparison_run_id == run.id,
            ComparisonResult.supplier_id == supplier_id,
        )
    )
    if result is None:
        raise ValidationFailed("that supplier is not part of this comparison run")
    if result.eligibility is not Eligibility.ELIGIBLE:
        raise Conflict(
            f"supplier is {result.eligibility.value.lower()} in this run and cannot be awarded"
        )

    supplier = get_scoped(
        session, Supplier, supplier_id, actor.organization_id, label="supplier"
    )
    quote = get_scoped(session, Quote, result.quote_id, actor.organization_id, label="quote")

    award = AwardDecision(
        organization_id=actor.organization_id,
        rfq_id=rfq.id,
        comparison_run_id=run.id,
        supplier_id=supplier.id,
        quote_id=quote.id,
        proposed_by=actor.user_id,
        rationale=rationale.strip(),
        deviations=deviations or [],
        decision="PENDING",
    )
    session.add(award)
    session.flush()

    audit.record(
        session,
        actor=actor,
        action="award.proposed",
        object_type="AwardDecision",
        object_id=award.id,
        organization_id=actor.organization_id,
        after={
            "rfq_id": str(rfq.id),
            "supplier_id": str(supplier.id),
            "quote_id": str(quote.id),
            "quote_version": quote.version,
            "rank": result.rank,
            "tco": str(result.tco) if result.tco is not None else None,
        },
        metadata={"deviations": deviations or []},
    )
    return award


def decide_award(
    session: Session,
    *,
    actor: Actor,
    award_id: uuid.UUID,
    decision: ApprovalDecision,
    reason: str,
    expected_version: int | None = None,
) -> AwardDecision:
    actor.require(Perm.AWARD_DECIDE)
    if decision is ApprovalDecision.PENDING:
        raise ValidationFailed("decision must be APPROVED or REJECTED")
    if not reason.strip():
        raise ValidationFailed("a decision reason is required")

    award = get_scoped(
        session, AwardDecision, award_id, actor.organization_id, label="award"
    )
    if award.decision != "PENDING":
        raise Conflict(f"award has already been decided ({award.decision})")
    if expected_version is not None and award.version != expected_version:
        raise VersionMismatch(
            f"award is at version {award.version}, not {expected_version}"
        )

    # The proposer may not approve their own award proposal.
    actor.assert_not_self(award.proposed_by, action="approve")

    rfq = get_scoped(session, RFQ, award.rfq_id, actor.organization_id, label="RFQ")
    if rfq.status not in (RFQStatus.OPEN, RFQStatus.CLOSED, RFQStatus.EVALUATION):
        raise Conflict(f"RFQ cannot be awarded from status {rfq.status.value}")
    run = get_scoped(
        session, ComparisonRun, award.comparison_run_id, actor.organization_id,
        label="comparison run",
    )
    if run.status is not RunStatus.COMPLETED:
        raise Conflict("the comparison run for this award is no longer complete")

    approval = Approval(
        organization_id=actor.organization_id,
        object_type="AwardDecision",
        object_id=award.id,
        object_version=award.version + 1,
        policy_id=run.policy_id,
        policy_version=run.policy_version,
        approver_id=actor.user_id,
        decision=decision,
        reason=reason.strip(),
        decided_at=datetime.now(UTC),
    )
    session.add(approval)
    session.flush()

    award.decision = decision.value
    award.decided_by = actor.user_id
    award.decided_at = datetime.now(UTC)
    award.decision_reason = reason.strip()
    award.approval_id = approval.id
    award.version += 1

    if decision is ApprovalDecision.APPROVED:
        if rfq.status is RFQStatus.OPEN:
            transition(RFQ_TRANSITIONS, rfq.status, RFQStatus.CLOSED, object_label="RFQ")
            rfq.status = RFQStatus.CLOSED
        if rfq.status is RFQStatus.CLOSED:
            transition(RFQ_TRANSITIONS, rfq.status, RFQStatus.EVALUATION, object_label="RFQ")
            rfq.status = RFQStatus.EVALUATION
        if rfq.status is RFQStatus.EVALUATION:
            transition(RFQ_TRANSITIONS, rfq.status, RFQStatus.AWARDED, object_label="RFQ")
            rfq.status = RFQStatus.AWARDED
            rfq.version += 1

    session.flush()

    audit.record(
        session,
        actor=actor,
        action=f"award.{decision.value.lower()}",
        object_type="AwardDecision",
        object_id=award.id,
        organization_id=actor.organization_id,
        before={"decision": "PENDING"},
        after={
            "decision": award.decision,
            "approval_id": str(approval.id),
            "rfq_status": rfq.status.value,
        },
        before_version=award.version - 1,
        after_version=award.version,
        metadata={"reason": reason.strip()},
    )
    return award


def get_award(session: Session, *, actor: Actor, award_id: uuid.UUID) -> AwardDecision:
    actor.require(Perm.RFQ_READ)
    return get_scoped(session, AwardDecision, award_id, actor.organization_id, label="award")


def list_awards(
    session: Session, *, actor: Actor, rfq_id: uuid.UUID | None = None
) -> list[AwardDecision]:
    actor.require(Perm.RFQ_READ)
    stmt = select(AwardDecision).where(
        AwardDecision.organization_id == actor.organization_id
    )
    if rfq_id is not None:
        stmt = stmt.where(AwardDecision.rfq_id == rfq_id)
    return list(session.scalars(stmt.order_by(AwardDecision.created_at.desc())))

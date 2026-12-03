"""Supplier discovery and RFQ creation."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.errors import Conflict, ValidationFailed
from ...core.permissions import Actor, Perm
from ...core.state_machines import RFQ_TRANSITIONS, RFQStatus, RequestStatus
from ...db.scoping import get_scoped
from ..audit import service as audit
from ..requisitions.models import PurchaseRequest
from ..suppliers.models import EvidenceType, Supplier, SupplierEvidence, SupplierStatus
from .eligibility import (
    ConstraintOutcome,
    RequirementKind,
    SupplierFacts,
    Verdict,
    evaluate,
    requirements_from_request_lines,
)
from .models import EvaluationPolicy, RFQ, RFQSupplier, RFQSupplierStatus

DEFAULT_WEIGHTS = {
    "tco": "40",
    "delivery": "20",
    "payment_terms": "10",
    "warranty": "10",
    "coverage": "15",
    "evidence": "5",
}


def default_policy(session: Session, *, organization_id: uuid.UUID) -> EvaluationPolicy | None:
    return session.scalar(
        select(EvaluationPolicy).where(
            EvaluationPolicy.organization_id == organization_id,
            EvaluationPolicy.is_active.is_(True),
        )
    )


def ensure_default_policy(
    session: Session, *, actor: Actor, currency: str = "USD"
) -> EvaluationPolicy:
    existing = default_policy(session, organization_id=actor.organization_id)
    if existing:
        return existing
    policy = EvaluationPolicy(
        organization_id=actor.organization_id,
        name="Default evaluation policy",
        version="1.0",
        currency=currency.upper(),
        weights=DEFAULT_WEIGHTS,
        thresholds={"price_variance_percent": "2", "min_extraction_confidence": "0.8"},
        cost_model={
            "include_freight": True,
            "include_insurance": True,
            "include_duties": True,
            "include_handling": True,
            "include_warranty": True,
            "cost_of_capital_percent": "10",
            "apply_early_payment_discount": True,
            "tax_recoverable": True,
        },
        created_by=actor.user_id,
        is_active=True,
    )
    session.add(policy)
    session.flush()
    return policy


def _facts_for_supplier(
    session: Session, supplier: Supplier
) -> SupplierFacts:
    evidence_rows = list(
        session.scalars(
            select(SupplierEvidence).where(SupplierEvidence.supplier_id == supplier.id)
        )
    )
    certifications = frozenset(
        e.observed_value
        for e in evidence_rows
        if e.evidence_type is EvidenceType.CERTIFICATION
    )
    evidence_by_kind: dict[str, str] = {}
    for row in evidence_rows:
        evidence_by_kind.setdefault(row.evidence_type.value, str(row.id))

    # A certification present only as supplier-stated text still counts for
    # filtering, but the outcome records that it is unverified, which is what
    # the evidence component of the score then reflects.
    return SupplierFacts(
        supplier_id=str(supplier.id),
        lead_time_days=supplier.typical_lead_time_days,
        capacity_units=supplier.capacity_units,
        certifications=certifications,
        country=supplier.country,
        region=supplier.region,
        minimum_order_value=supplier.minimum_order_value,
        currency=supplier.currency,
        is_active=supplier.status is SupplierStatus.ACTIVE,
        evidence_by_kind=evidence_by_kind,
    )


def discover_suppliers(
    session: Session,
    *,
    actor: Actor,
    request_id: uuid.UUID,
    limit: int = 25,
) -> dict:
    """Evaluate every active supplier against the request's hard constraints.

    Ordering is deterministic and independent of score: eligible suppliers are
    ordered by name, ineligible ones follow with their exclusion reasons. This
    is a shortlist, not a recommendation -- ranking happens at comparison time
    when actual prices exist.
    """
    actor.require(Perm.SUPPLIER_SEARCH)
    request = get_scoped(session, PurchaseRequest, request_id, actor.organization_id, label="request")

    raw_requirements: list[dict] = []
    for line in request.lines:
        raw_requirements.extend(line.mandatory_requirements or [])
    if not raw_requirements:
        raise ValidationFailed(
            "this request has no mandatory requirements; discovery would be an "
            "unfiltered supplier list. Add at least one hard constraint."
        )
    requirements = requirements_from_request_lines(raw_requirements)

    suppliers = list(
        session.scalars(
            select(Supplier)
            .where(
                Supplier.organization_id == actor.organization_id,
                Supplier.status == SupplierStatus.ACTIVE,
            )
            .order_by(Supplier.legal_name)
        )
    )

    eligible: list[dict] = []
    excluded: list[dict] = []
    for supplier in suppliers:
        facts = _facts_for_supplier(session, supplier)
        result = evaluate(requirements, facts)
        payload = {
            "supplier_id": str(supplier.id),
            "legal_name": supplier.legal_name,
            "display_name": supplier.display_name,
            "country": supplier.country,
            "region": supplier.region,
            "lead_time_days": supplier.typical_lead_time_days,
            "capacity_units": supplier.capacity_units,
            "currency": supplier.currency,
            "outcomes": [_outcome_json(o) for o in result.outcomes],
            "summary": result.summary(),
        }
        if result.eligible:
            eligible.append(payload)
        else:
            payload["exclusions"] = [
                _outcome_json(o) for o in result.exclusions
            ]
            excluded.append(payload)

    audit.record(
        session,
        actor=actor,
        action="sourcing.discovery_run",
        object_type="PurchaseRequest",
        object_id=request.id,
        organization_id=actor.organization_id,
        after={"eligible": len(eligible), "excluded": len(excluded)},
        metadata={"requirements": [r.kind.value for r in requirements]},
    )
    return {
        "request_id": str(request.id),
        "requirements": [
            {"kind": r.kind.value, "value": r.value, "label": r.describe()}
            for r in requirements
        ],
        "eligible": eligible[:limit],
        "excluded": excluded[:limit],
        "counts": {"eligible": len(eligible), "excluded": len(excluded)},
    }


def _outcome_json(outcome: ConstraintOutcome) -> dict:
    return {
        "requirement": outcome.requirement.kind.value,
        "value": str(outcome.requirement.value),
        "verdict": outcome.verdict.value,
        "observed": None if outcome.observed is None else str(outcome.observed),
        "detail": outcome.detail,
    }


def create_rfq(
    session: Session,
    *,
    actor: Actor,
    request_id: uuid.UUID,
    supplier_ids: list[uuid.UUID],
    response_deadline: datetime,
    required_documents: list[str] | None = None,
) -> RFQ:
    actor.require(Perm.RFQ_CREATE)
    request = get_scoped(session, PurchaseRequest, request_id, actor.organization_id, label="request")
    if request.status not in (
        RequestStatus.APPROVED, RequestStatus.SOURCING, RequestStatus.ORDERED
    ):
        raise Conflict(
            f"an RFQ can only be created from an approved request; "
            f"current status is {request.status.value}"
        )
    if not supplier_ids:
        raise ValidationFailed("an RFQ needs at least one invited supplier")
    if response_deadline.tzinfo is None:
        raise ValidationFailed("response_deadline must be timezone-aware")

    suppliers = list(
        session.scalars(
            select(Supplier).where(
                Supplier.organization_id == actor.organization_id,
                Supplier.id.in_(supplier_ids),
            )
        )
    )
    if len(suppliers) != len(set(supplier_ids)):
        raise ValidationFailed("one or more invited suppliers do not exist in this organisation")

    policy = ensure_default_policy(session, actor=actor, currency=request.currency)

    snapshot = {
        "request_id": str(request.id),
        "request_number": request.request_number,
        "request_version": request.version,
        "title": request.title,
        "currency": request.currency,
        "required_by": request.required_by.isoformat() if request.required_by else None,
        "lines": [
            {
                "position": line.position,
                "description": line.description,
                "specification": line.specification,
                "quantity": str(line.quantity),
                "unit": line.unit,
                "category": line.category,
                "mandatory_requirements": line.mandatory_requirements,
            }
            for line in request.lines
        ],
    }

    rfq = RFQ(
        organization_id=actor.organization_id,
        request_id=request.id,
        specification_snapshot=snapshot,
        response_deadline=response_deadline,
        currency=request.currency,
        delivery_location=request.delivery_location,
        required_documents=required_documents or [],
        evaluation_policy_id=policy.id,
        status=RFQStatus.DRAFT,
    )
    session.add(rfq)
    session.flush()

    now = datetime.now(UTC)
    for supplier in suppliers:
        session.add(
            RFQSupplier(
                organization_id=actor.organization_id,
                rfq_id=rfq.id,
                supplier_id=supplier.id,
                status=RFQSupplierStatus.INVITED,
                invited_at=now,
            )
        )

    if request.status is RequestStatus.APPROVED:
        request.status = RequestStatus.SOURCING
        request.version += 1

    session.flush()

    audit.record(
        session,
        actor=actor,
        action="rfq.created",
        object_type="RFQ",
        object_id=rfq.id,
        organization_id=actor.organization_id,
        after={
            "rfq_number": rfq.rfq_number,
            "invited": len(suppliers),
            "policy": policy.version,
        },
    )
    return rfq


def open_rfq(session: Session, *, actor: Actor, rfq_id: uuid.UUID) -> RFQ:
    actor.require(Perm.RFQ_CREATE)
    rfq = get_scoped(session, RFQ, rfq_id, actor.organization_id, label="RFQ")
    RFQ_TRANSITIONS[rfq.status]  # surface a KeyError as a programming error, not a runtime one
    from ...core.state_machines import transition

    transition(RFQ_TRANSITIONS, rfq.status, RFQStatus.OPEN, object_label="RFQ")
    rfq.status = RFQStatus.OPEN
    rfq.version += 1
    session.flush()
    audit.record(
        session,
        actor=actor,
        action="rfq.opened",
        object_type="RFQ",
        object_id=rfq.id,
        organization_id=actor.organization_id,
        after={"status": rfq.status.value},
    )
    return rfq


def close_rfq(session: Session, *, actor: Actor, rfq_id: uuid.UUID) -> RFQ:
    actor.require(Perm.RFQ_CREATE)
    from ...core.state_machines import transition

    rfq = get_scoped(session, RFQ, rfq_id, actor.organization_id, label="RFQ")
    transition(RFQ_TRANSITIONS, rfq.status, RFQStatus.CLOSED, object_label="RFQ")
    rfq.status = RFQStatus.CLOSED
    rfq.version += 1
    session.flush()
    audit.record(
        session,
        actor=actor,
        action="rfq.closed",
        object_type="RFQ",
        object_id=rfq.id,
        organization_id=actor.organization_id,
        after={"status": rfq.status.value},
    )
    return rfq


def get_rfq(session: Session, *, actor: Actor, rfq_id: uuid.UUID) -> RFQ:
    actor.require(Perm.RFQ_READ)
    return get_scoped(session, RFQ, rfq_id, actor.organization_id, label="RFQ")


def list_rfqs(
    session: Session, *, actor: Actor, request_id: uuid.UUID | None = None
) -> list[RFQ]:
    actor.require(Perm.RFQ_READ)
    stmt = select(RFQ).where(RFQ.organization_id == actor.organization_id)
    if request_id is not None:
        stmt = stmt.where(RFQ.request_id == request_id)
    return list(session.scalars(stmt.order_by(RFQ.created_at.desc())))


def list_policies(session: Session, *, actor: Actor) -> list[EvaluationPolicy]:
    actor.require(Perm.RFQ_READ)
    return list(
        session.scalars(
            select(EvaluationPolicy)
            .where(EvaluationPolicy.organization_id == actor.organization_id)
            .order_by(EvaluationPolicy.created_at.desc())
        )
    )

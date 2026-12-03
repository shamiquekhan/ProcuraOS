"""Comparison runs: eligibility, TCO, weighted ranking, reproducibility.

A run is a frozen evaluation. It records the policy snapshot and the exact
quote versions used, so recomputing it later with the same inputs must produce
the same numbers. Ineligible quotes are persisted too -- a shortlist that only
shows winners cannot be audited.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.errors import Conflict, ValidationFailed
from ...core.money import Money
from ...core.permissions import Actor, Perm
from ...core.state_machines import QuoteStatus, RFQStatus
from ...db.scoping import get_scoped
from ..audit import service as audit
from ..quotations.models import Quote
from ..quotations.normalization import parse_payment_terms
from ..requisitions.models import PurchaseRequest
from ..sourcing.eligibility import (
    Requirement,
    RequirementKind,
    SupplierFacts,
    Verdict,
    evaluate,
    requirements_from_request_lines,
)
from ..sourcing.models import EvaluationPolicy, RFQ
from ..suppliers.models import EvidenceType, Supplier, SupplierEvidence
from .models import (
    ComparisonResult,
    ComparisonRun,
    Eligibility,
    RunStatus,
)
from .scoring import ScoreInput, ScoringPolicy, minmax_price_scores, score_quotes
from .tco import CostPolicy, PaymentTermsParsed, compute_tco


def _policy_from_model(policy: EvaluationPolicy) -> tuple[ScoringPolicy, CostPolicy]:
    weights = {k: Decimal(str(v)) for k, v in policy.weights.items()}
    scoring = ScoringPolicy(
        weights=weights,
        target_delivery_days=int(policy.thresholds.get("target_delivery_days", 7)),
        max_delivery_days=int(policy.thresholds.get("max_delivery_days", 90)),
    )
    cost_model = policy.cost_model or {}
    cost = CostPolicy(
        include_freight=bool(cost_model.get("include_freight", True)),
        include_insurance=bool(cost_model.get("include_insurance", True)),
        include_duties=bool(cost_model.get("include_duties", True)),
        include_handling=bool(cost_model.get("include_handling", True)),
        include_warranty=bool(cost_model.get("include_warranty", True)),
        cost_of_capital_percent=Decimal(str(cost_model.get("cost_of_capital_percent", "10"))),
        apply_early_payment_discount=bool(
            cost_model.get("apply_early_payment_discount", True)
        ),
        tax_recoverable=bool(cost_model.get("tax_recoverable", True)),
    )
    return scoring, cost


def _quote_facts(
    session: Session, supplier: Supplier, quote: Quote
) -> SupplierFacts:
    certs = frozenset(
        e.observed_value
        for e in session.scalars(
            select(SupplierEvidence).where(
                SupplierEvidence.supplier_id == supplier.id,
                SupplierEvidence.evidence_type == EvidenceType.CERTIFICATION,
            )
        )
    )
    return SupplierFacts(
        supplier_id=str(supplier.id),
        lead_time_days=(
            quote.delivery_days
            if quote.delivery_days is not None
            else supplier.typical_lead_time_days
        ),
        capacity_units=supplier.capacity_units,
        certifications=certs,
        country=supplier.country,
        region=supplier.region,
        minimum_order_value=supplier.minimum_order_value,
        currency=quote.currency,
        warranty_months=quote.warranty_months,
        is_active=supplier.status.value == "ACTIVE",
    )


def _covered_request_lines(quote: Quote, request: PurchaseRequest) -> int:
    """Count request lines with a matching quote line.

    Matching prefers an explicit ``request_line_id`` and otherwise falls back
    to position, which is how manually entered quotes are structured.
    """
    by_request_id = {
        line.request_line_id for line in quote.lines if line.request_line_id is not None
    }
    positions = {line.position for line in quote.lines}
    covered = 0
    for request_line in request.lines:
        if request_line.id in by_request_id or request_line.position in positions:
            covered += 1
    return covered


def run_comparison(
    session: Session,
    *,
    actor: Actor,
    rfq_id: uuid.UUID,
    policy_id: uuid.UUID | None = None,
    quote_ids: list[uuid.UUID] | None = None,
) -> ComparisonRun:
    actor.require(Perm.COMPARISON_RUN)
    rfq = get_scoped(session, RFQ, rfq_id, actor.organization_id, label="RFQ")
    if rfq.status not in (RFQStatus.OPEN, RFQStatus.CLOSED, RFQStatus.EVALUATION):
        raise Conflict(
            f"comparison requires an open or closed RFQ; current status is {rfq.status.value}"
        )

    policy = (
        session.get(EvaluationPolicy, policy_id)
        if policy_id
        else session.get(EvaluationPolicy, rfq.evaluation_policy_id)
    )
    if policy is None or policy.organization_id != actor.organization_id:
        raise ValidationFailed("evaluation policy not found for this organisation")

    stmt = select(Quote).where(
        Quote.organization_id == actor.organization_id,
        Quote.rfq_id == rfq.id,
    )
    if quote_ids:
        stmt = stmt.where(Quote.id.in_(quote_ids))
    else:
        # Latest validated version per supplier.
        stmt = stmt.where(Quote.status == QuoteStatus.VALIDATED)
    quotes = list(session.scalars(stmt.order_by(Quote.supplier_id, Quote.version.desc())))
    if not quotes:
        raise ValidationFailed(
            "no validated quotes to compare; validate at least one quote first"
        )

    latest: dict[uuid.UUID, Quote] = {}
    for quote in quotes:
        latest.setdefault(quote.supplier_id, quote)
    quotes = list(latest.values())
    if len(quotes) < 1:
        raise ValidationFailed("no quotes available for comparison")

    scoring_policy, cost_policy = _policy_from_model(policy)

    request = session.get(PurchaseRequest, rfq.request_id)
    if request is None:
        raise ValidationFailed("RFQ references a missing purchase request")

    requirements: list[Requirement] = []
    for line in request.lines:
        requirements.extend(requirements_from_request_lines(line.mandatory_requirements or []))

    run = ComparisonRun(
        organization_id=actor.organization_id,
        rfq_id=rfq.id,
        policy_id=policy.id,
        policy_version=policy.version,
        policy_snapshot={
            "scoring": scoring_policy.to_snapshot(),
            "cost": cost_policy.to_snapshot(),
        },
        quote_version_snapshot=[
            {
                "quote_id": str(q.id),
                "supplier_id": str(q.supplier_id),
                "version": q.version,
            }
            for q in quotes
        ],
        status=RunStatus.PENDING,
        created_by=actor.user_id,
    )
    session.add(run)
    session.flush()

    prepared: list[dict] = []
    for quote in quotes:
        supplier = session.get(Supplier, quote.supplier_id)
        if supplier is None:
            continue
        facts = _quote_facts(session, supplier, quote)
        eligibility = evaluate(requirements, facts)

        tco_breakdown = None
        tco_error = None
        try:
            terms = parse_payment_terms(quote.payment_terms)
            parsed_terms = PaymentTermsParsed(
                raw=terms.raw,
                net_days=terms.net_days,
                discount_percent=terms.discount_percent,
                discount_days=terms.discount_days,
                is_cod=terms.is_cod,
                is_prepaid=terms.is_prepaid,
                prepayment_days=terms.net_days if terms.is_prepaid else 0,
            )
            tco_breakdown = compute_tco(
                currency=quote.currency,
                lines=[
                    {
                        "description": line.description,
                        "quantity": line.quantity,
                        "unit_price": line.unit_price,
                        "tax_percent": line.tax_percent,
                    }
                    for line in quote.lines
                ],
                costs=[
                    {
                        "cost_type": cost.cost_type.value,
                        "amount": cost.amount,
                        "is_recoverable": cost.is_recoverable,
                    }
                    for cost in quote.costs
                ],
                payment_terms=parsed_terms,
                policy=cost_policy,
            )
        except ValidationFailed as exc:
            tco_error = exc.message

        covered = _covered_request_lines(quote, request)
        prepared.append(
            {
                "quote": quote,
                "supplier": supplier,
                "eligibility": eligibility,
                "tco": tco_breakdown,
                "tco_error": tco_error,
                "covered": covered,
                "terms": parse_payment_terms(quote.payment_terms),
            }
        )

    eligible_rows = [
        row
        for row in prepared
        if row["eligibility"].eligible and row["tco"] is not None
    ]

    score_inputs = [
        ScoreInput(
            supplier_id=str(row["supplier"].id),
            quote_id=str(row["quote"].id),
            tco=row["tco"].tco.amount if row["tco"] and row["tco"].tco else None,
            delivery_days=row["quote"].delivery_days
            or row["supplier"].typical_lead_time_days,
            net_days=row["terms"].net_days,
            discount_percent=row["terms"].discount_percent,
            warranty_months=row["quote"].warranty_months,
            covered_lines=row["covered"],
            total_lines=len(request.lines),
            verified_requirements=_verified_count(row),
            total_requirements=max(len(requirements), 1),
        )
        for row in eligible_rows
    ]
    scores = {
        r.quote_id: r for r in score_quotes(score_inputs, scoring_policy)
    } if score_inputs else {}

    ranked_ids = [
        r.quote_id
        for r in sorted(
            (s for s in scores.values() if s.weighted_total is not None),
            key=lambda s: s.weighted_total,  # type: ignore[arg-type,return-value]
            reverse=True,
        )
    ]
    rank_by_quote = {qid: idx + 1 for idx, qid in enumerate(ranked_ids)}

    for row in prepared:
        quote = row["quote"]
        tco = row["tco"]
        score = scores.get(str(quote.id))

        if not row["eligibility"].eligible:
            eligibility_value = Eligibility.INELIGIBLE
        elif tco is None or not tco.is_complete:
            eligibility_value = Eligibility.INCOMPLETE
        else:
            eligibility_value = Eligibility.ELIGIBLE

        result = ComparisonResult(
            organization_id=actor.organization_id,
            comparison_run_id=run.id,
            supplier_id=row["supplier"].id,
            quote_id=quote.id,
            eligibility=eligibility_value,
            exclusions=[
                {
                    "requirement": o.requirement.kind.value,
                    "verdict": o.verdict.value,
                    "detail": o.detail,
                }
                for o in row["eligibility"].exclusions
            ],
            quoted_subtotal=(
                Money(
                    sum(
                        (line.line_total for line in quote.lines),
                        Decimal("0"),
                    ),
                    quote.currency,
                ).amount
            ),
            delivered_cost=tco.landed_cost.amount if tco and tco.landed_cost else None,
            financing_cost=(
                (tco.financing_benefit.amount if tco and tco.financing_benefit else Decimal("0"))
            ),
            tco=tco.tco.amount if tco and tco.tco else None,
            currency=quote.currency,
            cost_breakdown=tco.to_dict() if tco else {"error": row["tco_error"]},
            weighted_score=score.weighted_total if score else None,
            score_components=(
                {k: str(v) if v is not None else None for k, v in score.components.items()}
                if score
                else {}
            ),
            rank=rank_by_quote.get(str(quote.id)),
            completeness={
                "covered_lines": row["covered"],
                "total_lines": len(request.lines),
                "missing_inputs": tco.missing_inputs if tco else ["no TCO"],
                "has_tco": tco is not None,
            },
        )
        session.add(result)

    run.status = RunStatus.COMPLETED
    session.flush()

    audit.record(
        session,
        actor=actor,
        action="comparison.completed",
        object_type="ComparisonRun",
        object_id=run.id,
        organization_id=actor.organization_id,
        after={
            "rfq_id": str(rfq.id),
            "policy_version": policy.version,
            "quotes_evaluated": len(prepared),
            "eligible": len(eligible_rows),
        },
    )
    return run


def _verified_count(row: dict) -> int:
    outcomes = row["eligibility"].outcomes
    return sum(1 for o in outcomes if o.verdict is Verdict.PASS)


def get_run(session: Session, *, actor: Actor, run_id: uuid.UUID) -> ComparisonRun:
    actor.require(Perm.COMPARISON_READ)
    return get_scoped(session, ComparisonRun, run_id, actor.organization_id, label="comparison run")


def list_runs(
    session: Session, *, actor: Actor, rfq_id: uuid.UUID
) -> list[ComparisonRun]:
    actor.require(Perm.COMPARISON_READ)
    return list(
        session.scalars(
            select(ComparisonRun)
            .where(
                ComparisonRun.organization_id == actor.organization_id,
                ComparisonRun.rfq_id == rfq_id,
            )
            .order_by(ComparisonRun.created_at.desc())
        )
    )


def results_for(session: Session, run: ComparisonRun) -> list[ComparisonResult]:
    return list(
        session.scalars(
            select(ComparisonResult)
            .where(ComparisonResult.comparison_run_id == run.id)
            .order_by(
                ComparisonResult.rank.is_(None),
                ComparisonResult.rank,
                ComparisonResult.tco,
            )
        )
    )

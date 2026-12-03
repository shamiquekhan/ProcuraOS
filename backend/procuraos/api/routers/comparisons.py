"""Comparisons and award decisions."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...core.permissions import Actor
from ...core.state_machines import ApprovalDecision
from ...modules.comparison import awards, service as comparisons
from .. import serializers
from ..deps import current_actor, db_session
from ..schemas import AwardProposalIn, ComparisonIn, DecisionIn

router = APIRouter(tags=["comparison"])


@router.post("/rfqs/{rfq_id}/comparisons", status_code=201)
def run_comparison(
    rfq_id: uuid.UUID,
    payload: ComparisonIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    run = comparisons.run_comparison(
        session,
        actor=actor,
        rfq_id=rfq_id,
        policy_id=payload.policy_id,
        quote_ids=payload.quote_ids,
    )
    results = comparisons.results_for(session, run)
    return serializers.comparison_run_dict(session, run, results)


@router.get("/rfqs/{rfq_id}/comparisons")
def list_runs(
    rfq_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    runs = comparisons.list_runs(session, actor=actor, rfq_id=rfq_id)
    return {"comparisons": [serializers.comparison_run_dict(session, r) for r in runs]}


@router.get("/comparisons/{run_id}")
def get_run(
    run_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    run = comparisons.get_run(session, actor=actor, run_id=run_id)
    results = comparisons.results_for(session, run)
    return serializers.comparison_run_dict(session, run, results)


@router.post("/comparisons/{run_id}/awards", status_code=201)
def propose_award(
    run_id: uuid.UUID,
    payload: AwardProposalIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    award = awards.propose_award(
        session,
        actor=actor,
        run_id=run_id,
        supplier_id=payload.supplier_id,
        rationale=payload.rationale,
        deviations=payload.deviations,
    )
    return serializers.award_dict(session, award)


@router.get("/awards")
def list_awards(
    rfq_id: uuid.UUID | None = Query(default=None),
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    rows = awards.list_awards(session, actor=actor, rfq_id=rfq_id)
    return {"awards": [serializers.award_dict(session, a) for a in rows]}


@router.get("/awards/{award_id}")
def get_award(
    award_id: uuid.UUID,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    return serializers.award_dict(
        session, awards.get_award(session, actor=actor, award_id=award_id)
    )


@router.post("/awards/{award_id}/decision")
def decide_award(
    award_id: uuid.UUID,
    payload: DecisionIn,
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    award = awards.decide_award(
        session,
        actor=actor,
        award_id=award_id,
        decision=ApprovalDecision(payload.decision),
        reason=payload.reason,
        expected_version=payload.expected_version,
    )
    return serializers.award_dict(session, award)

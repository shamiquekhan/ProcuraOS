from decimal import Decimal

import pytest

from procuraos.core.errors import ValidationFailed
from procuraos.modules.comparison.scoring import (
    ScoreInput,
    ScoringPolicy,
    coverage_score,
    delivery_score,
    minmax_price_scores,
    payment_terms_score,
    rank,
    score_quotes,
)

D = Decimal


def policy(**over) -> ScoringPolicy:
    weights = {
        "tco": D("40"),
        "delivery": D("20"),
        "payment_terms": D("10"),
        "warranty": D("10"),
        "coverage": D("15"),
        "evidence": D("5"),
    }
    weights.update(over.pop("weights", {}))
    return ScoringPolicy(weights=weights, **over)


def si(**kw) -> ScoreInput:
    base = dict(
        supplier_id="s",
        quote_id="q",
        tco=D("1000"),
        delivery_days=7,
        net_days=30,
        discount_percent=D("0"),
        warranty_months=24,
        covered_lines=10,
        total_lines=10,
        verified_requirements=5,
        total_requirements=5,
    )
    base.update(kw)
    return ScoreInput(**base)


def test_weights_must_sum_to_100():
    with pytest.raises(ValidationFailed, match="sum to 100"):
        ScoringPolicy(weights={"tco": D("50"), "delivery": D("20")})


def test_unknown_component_rejected():
    with pytest.raises(ValidationFailed, match="unknown scoring components"):
        ScoringPolicy(weights={"tco": D("50"), "vibes": D("50")})


def test_delivery_score_at_target_is_100():
    assert delivery_score(7, policy()) == D("100")


def test_delivery_score_falls_off_at_max():
    p = policy(target_delivery_days=7, max_delivery_days=90)
    assert delivery_score(90, p) == D("0")


def test_delivery_score_never_negative():
    p = policy(target_delivery_days=7, max_delivery_days=90)
    assert delivery_score(500, p) == D("0")


def test_unknown_delivery_returns_none_not_zero():
    assert delivery_score(None, policy()) is None


def test_payment_score_prefers_longer_terms():
    """For a buyer, holding cash longer is better: Net 90 beats Net 30."""
    assert payment_terms_score(90, D("0")) > payment_terms_score(30, D("0"))


def test_payment_score_saturates_and_caps():
    assert payment_terms_score(365, D("0")) == D("100")
    assert payment_terms_score(0, D("10")) == D("100")
    assert payment_terms_score(0, D("0")) == D("0")


def test_minmax_price_scores_cheapest_is_100():
    scores = minmax_price_scores([D("100"), D("200")])
    assert scores[0] == D("100")
    assert scores[1] == D("0")


def test_minmax_all_equal_gives_all_100():
    assert minmax_price_scores([D("100"), D("100")]) == [D("100"), D("100")]


def test_coverage_score():
    assert coverage_score(5, 10) == D("50")
    assert coverage_score(0, 0) == D("0")


def test_scoring_excludes_missing_components_and_renormalises():
    """A quote with no warranty data is not punished, it just has fewer inputs."""
    results = score_quotes([si(warranty_months=None)], policy())
    r = results[0]
    assert r.components["warranty"] is None
    assert r.weighted_total is not None
    assert any("warranty unknown" in n for n in r.notes)


def test_scoring_is_deterministic():
    inputs = [si(quote_id="a", tco=D("1000")), si(quote_id="b", tco=D("1200"), supplier_id="s2")]
    first = score_quotes(inputs, policy())
    second = score_quotes(inputs, policy())
    assert [r.weighted_total for r in first] == [r.weighted_total for r in second]


def test_cheaper_quote_scores_higher_on_price_component():
    inputs = [
        si(quote_id="cheap", tco=D("1000")),
        si(quote_id="dear", supplier_id="s2", tco=D("2000")),
    ]
    results = {r.quote_id: r for r in score_quotes(inputs, policy())}
    assert results["cheap"].components["tco"] > results["dear"].components["tco"]


def test_rank_orders_descending_and_drops_unscored():
    inputs = [
        si(quote_id="fast", supplier_id="a", delivery_days=1, tco=D("900")),
        si(quote_id="slow", supplier_id="b", delivery_days=80, tco=D("2000")),
    ]
    results = rank(score_quotes(inputs, policy()))
    assert results[0].quote_id == "fast"
    assert len(results) == 2


def test_all_components_present_in_result():
    r = score_quotes([si()], policy())[0]
    assert set(r.components) == {
        "tco", "delivery", "payment_terms", "warranty", "coverage", "evidence",
    }


def test_policy_snapshot_is_serialisable():
    import json

    json.dumps(policy().to_snapshot())

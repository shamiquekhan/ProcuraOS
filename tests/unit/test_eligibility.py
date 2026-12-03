from decimal import Decimal

from procuraos.modules.sourcing.eligibility import (
    ConstraintOutcome,
    EligibilityResult,
    Requirement,
    RequirementKind,
    SupplierFacts,
    Verdict,
    evaluate,
    requirements_from_request_lines,
)

D = Decimal


def facts(**kw) -> SupplierFacts:
    base = dict(supplier_id="s1", is_active=True)
    base.update(kw)
    return SupplierFacts(**base)


def test_no_requirements_means_eligible():
    result = evaluate([], facts())
    assert result.eligible


def test_delivery_within_limit_passes():
    result = evaluate(
        [Requirement(RequirementKind.DELIVERY_DAYS, 21)], facts(lead_time_days=14)
    )
    assert result.eligible


def test_delivery_over_limit_fails():
    result = evaluate(
        [Requirement(RequirementKind.DELIVERY_DAYS, 21)], facts(lead_time_days=35)
    )
    assert not result.eligible
    assert result.exclusions[0].verdict is Verdict.FAIL


def test_unknown_delivery_is_not_a_pass():
    """The core rule: missing evidence must not silently satisfy a constraint."""
    result = evaluate(
        [Requirement(RequirementKind.DELIVERY_DAYS, 21)], facts(lead_time_days=None)
    )
    assert not result.eligible
    assert result.exclusions[0].verdict is Verdict.UNKNOWN
    assert result.has_unknowns


def test_one_failure_blocks_regardless_of_other_passes():
    reqs = [
        Requirement(RequirementKind.DELIVERY_DAYS, 21),
        Requirement(RequirementKind.CAPACITY, 100),
    ]
    result = evaluate(reqs, facts(lead_time_days=10, capacity_units=50))
    assert not result.eligible
    assert len(result.exclusions) == 1
    assert result.exclusions[0].requirement.kind is RequirementKind.CAPACITY


def test_certification_matching_is_normalised():
    result = evaluate(
        [Requirement(RequirementKind.CERTIFICATION, "ISO 9001")],
        facts(certifications=frozenset({"iso-9001"})),
    )
    assert result.eligible


def test_missing_certification_list_is_unknown_not_fail():
    result = evaluate(
        [Requirement(RequirementKind.CERTIFICATION, "ISO 9001")],
        facts(certifications=frozenset()),
    )
    assert result.exclusions[0].verdict is Verdict.UNKNOWN


def test_certification_absent_from_a_known_list_fails():
    result = evaluate(
        [Requirement(RequirementKind.CERTIFICATION, "ISO 9001")],
        facts(certifications=frozenset({"ISO 14001"})),
    )
    assert result.exclusions[0].verdict is Verdict.FAIL


def test_min_order_value_compares_against_requirement():
    ok = evaluate(
        [Requirement(RequirementKind.MIN_ORDER_VALUE, "5000")],
        facts(minimum_order_value=D("1000")),
    )
    assert ok.eligible
    bad = evaluate(
        [Requirement(RequirementKind.MIN_ORDER_VALUE, "5000")],
        facts(minimum_order_value=D("9000")),
    )
    assert not bad.eligible


def test_currency_requirement():
    result = evaluate(
        [Requirement(RequirementKind.CURRENCY, "usd")], facts(currency="USD")
    )
    assert result.eligible


def test_inactive_supplier_fails_status_requirement():
    result = evaluate(
        [Requirement(RequirementKind.SUPPLIER_STATUS, True)], facts(is_active=False)
    )
    assert not result.eligible


def test_requirements_from_lines_rejects_unknown_kind():
    import pytest

    with pytest.raises(ValueError):
        requirements_from_request_lines([{"kind": "NOT_A_THING", "value": 1}])


def test_summary_distinguishes_unknown_from_fail():
    unknown = evaluate(
        [Requirement(RequirementKind.DELIVERY_DAYS, 21)], facts(lead_time_days=None)
    )
    assert "Cannot confirm" in unknown.summary()
    fail = evaluate(
        [Requirement(RequirementKind.DELIVERY_DAYS, 21)], facts(lead_time_days=99)
    )
    assert fail.summary().startswith("Excluded:")

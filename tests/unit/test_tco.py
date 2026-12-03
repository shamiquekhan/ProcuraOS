from decimal import Decimal

import pytest

from procuraos.core.errors import ValidationFailed
from procuraos.modules.comparison.tco import (
    CostPolicy,
    PaymentTermsParsed,
    compute_tco,
)

D = Decimal

NET30 = PaymentTermsParsed(raw="Net 30", net_days=30)
NET0 = PaymentTermsParsed(raw="COD", net_days=0)


def policy(**kw) -> CostPolicy:
    base = dict(cost_of_capital_percent=D("0"))
    base.update(kw)
    return CostPolicy(**base)


def test_simple_tco_with_no_costs_and_no_financing():
    result = compute_tco(
        currency="USD",
        lines=[{"description": "laptop", "quantity": "50", "unit_price": "800.00", "tax_percent": "0"}],
        costs=[],
        payment_terms=NET0,
        policy=policy(),
    )
    assert result.net_merchandise.amount == D("40000.00")
    assert result.tco.amount == D("40000.00")


def test_freight_and_insurance_are_included_when_policy_says_so():
    result = compute_tco(
        currency="USD",
        lines=[{"description": "laptop", "quantity": "10", "unit_price": "1000", "tax_percent": "0"}],
        costs=[
            {"cost_type": "FREIGHT", "amount": "500"},
            {"cost_type": "INSURANCE", "amount": "200"},
        ],
        payment_terms=NET0,
        policy=policy(),
    )
    assert result.landed_cost.amount == D("10700.00")
    assert result.freight.amount == D("500.00")
    assert result.insurance.amount == D("200.00")


def test_freight_can_be_excluded_by_policy():
    result = compute_tco(
        currency="USD",
        lines=[{"description": "x", "quantity": "1", "unit_price": "100", "tax_percent": "0"}],
        costs=[{"cost_type": "FREIGHT", "amount": "50"}],
        payment_terms=NET0,
        policy=policy(include_freight=False),
    )
    assert result.landed_cost.amount == D("100.00")


def test_recoverable_tax_is_not_economic_cost():
    result = compute_tco(
        currency="USD",
        lines=[{"description": "x", "quantity": "1", "unit_price": "100", "tax_percent": "18"}],
        costs=[],
        payment_terms=NET0,
        policy=policy(tax_recoverable=True),
    )
    assert result.recoverable_tax.amount == D("18.00")
    assert result.non_recoverable_tax.amount == D("0.00")
    assert result.tco.amount == D("100.00")


def test_non_recoverable_tax_is_added_to_tco():
    result = compute_tco(
        currency="USD",
        lines=[{"description": "x", "quantity": "1", "unit_price": "100", "tax_percent": "18"}],
        costs=[],
        payment_terms=NET0,
        policy=policy(tax_recoverable=False),
    )
    assert result.non_recoverable_tax.amount == D("18.00")
    assert result.tco.amount == D("118.00")


def test_missing_tax_rate_is_reported_not_assumed_zero():
    result = compute_tco(
        currency="USD",
        lines=[{"description": "x", "quantity": "1", "unit_price": "100"}],
        costs=[],
        payment_terms=NET0,
        policy=policy(),
    )
    assert not result.is_complete
    assert any("tax rate missing" in m for m in result.missing_inputs)


def test_deferred_payment_reduces_tco():
    """Interest earned on cash held for 30 days is a benefit to the buyer."""
    result = compute_tco(
        currency="USD",
        lines=[{"description": "x", "quantity": "1", "unit_price": "36500", "tax_percent": "0"}],
        costs=[],
        payment_terms=NET30,
        policy=policy(cost_of_capital_percent=D("10")),
    )
    # 36500 * 10% * 30/365 = 300
    assert result.financing_benefit.amount == D("300.00")
    assert result.tco.amount == D("36200.00")


def test_longer_payment_terms_lower_tco():
    short = compute_tco(
        currency="USD",
        lines=[{"description": "x", "quantity": "1", "unit_price": "1000", "tax_percent": "0"}],
        costs=[],
        payment_terms=PaymentTermsParsed(raw="Net 30", net_days=30),
        policy=policy(cost_of_capital_percent=D("12")),
    )
    long = compute_tco(
        currency="USD",
        lines=[{"description": "x", "quantity": "1", "unit_price": "1000", "tax_percent": "0"}],
        costs=[],
        payment_terms=PaymentTermsParsed(raw="Net 60", net_days=60),
        policy=policy(cost_of_capital_percent=D("12")),
    )
    assert long.tco < short.tco


def test_prepayment_adds_a_cost():
    terms = PaymentTermsParsed(
        raw="Prepaid", net_days=0, is_prepaid=True, prepayment_days=30
    )
    result = compute_tco(
        currency="USD",
        lines=[{"description": "x", "quantity": "1", "unit_price": "36500", "tax_percent": "0"}],
        costs=[],
        payment_terms=terms,
        policy=policy(cost_of_capital_percent=D("10")),
    )
    assert result.prepayment_cost.amount == D("300.00")
    assert result.tco.amount == D("36800.00")


def test_early_payment_discount_reduces_tco():
    terms = PaymentTermsParsed(
        raw="2/10 Net 30", net_days=30, discount_percent=D("2"), discount_days=10
    )
    result = compute_tco(
        currency="USD",
        lines=[{"description": "x", "quantity": "1", "unit_price": "1000", "tax_percent": "0"}],
        costs=[],
        payment_terms=terms,
        policy=policy(cost_of_capital_percent=D("0")),
    )
    assert result.early_payment_discount.amount == D("20.00")
    assert result.tco.amount == D("980.00")


def test_discount_ignored_when_policy_disables_it():
    terms = PaymentTermsParsed(
        raw="2/10 Net 30", net_days=30, discount_percent=D("2"), discount_days=10
    )
    result = compute_tco(
        currency="USD",
        lines=[{"description": "x", "quantity": "1", "unit_price": "1000", "tax_percent": "0"}],
        costs=[],
        payment_terms=terms,
        policy=policy(apply_early_payment_discount=False),
    )
    assert result.early_payment_discount.amount == D("0.00")


def test_unknown_cost_type_is_reported_not_ignored():
    result = compute_tco(
        currency="USD",
        lines=[{"description": "x", "quantity": "1", "unit_price": "100", "tax_percent": "0"}],
        costs=[{"cost_type": "BRIBERY", "amount": "10"}],
        payment_terms=NET0,
        policy=policy(),
    )
    assert any("not part of the configured cost model" in m for m in result.missing_inputs)


def test_recoverable_duty_is_excluded():
    result = compute_tco(
        currency="USD",
        lines=[{"description": "x", "quantity": "1", "unit_price": "100", "tax_percent": "0"}],
        costs=[{"cost_type": "DUTY", "amount": "10", "is_recoverable": True}],
        payment_terms=NET0,
        policy=policy(),
    )
    assert result.duties.amount == D("0.00")


def test_empty_lines_raises():
    with pytest.raises(ValidationFailed):
        compute_tco(
            currency="USD", lines=[], costs=[], payment_terms=NET0, policy=policy()
        )


def test_negative_quantity_raises():
    with pytest.raises(ValidationFailed, match="quantity must be positive"):
        compute_tco(
            currency="USD",
            lines=[{"description": "x", "quantity": "-1", "unit_price": "100"}],
            costs=[],
            payment_terms=NET0,
            policy=policy(),
        )


def test_breakdown_snapshot_is_json_safe():
    result = compute_tco(
        currency="USD",
        lines=[{"description": "x", "quantity": "1", "unit_price": "100", "tax_percent": "0"}],
        costs=[],
        payment_terms=NET0,
        policy=policy(),
    )
    d = result.to_dict()
    assert d["tco"] == "100.00"
    assert d["currency"] == "USD"
    import json

    json.dumps(d)

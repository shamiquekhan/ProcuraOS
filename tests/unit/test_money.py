from decimal import Decimal

import pytest

from procuraos.core.errors import ValidationFailed
from procuraos.core.money import Money, allocate, percent_of, to_decimal

D = Decimal


def test_float_is_rejected():
    with pytest.raises(ValidationFailed, match="JSON float"):
        Money(0.1, "USD")  # type: ignore[arg-type]


def test_decimal_addition_is_exact():
    a = Money(D("0.1"), "USD")
    b = Money(D("0.2"), "USD")
    assert (a + b).amount == D("0.3")


def test_quantization_to_minor_unit():
    assert Money(D("10.005"), "USD").amount == D("10.01")
    assert Money(D("10.004"), "USD").amount == D("10.00")


def test_jpy_has_no_minor_unit():
    assert Money(D("100.6"), "JPY").amount == D("101")
    assert Money(D("100.4"), "JPY").amount == D("100")


def test_currency_mismatch_raises():
    with pytest.raises(ValidationFailed, match="cannot combine"):
        Money(D("1"), "USD") + Money(D("1"), "EUR")


def test_unsupported_currency_raises():
    with pytest.raises(ValidationFailed, match="unsupported currency"):
        Money(D("1"), "XYZ")


def test_to_decimal_accepts_strings_and_ints():
    assert to_decimal("1,234.56") == D("1234.56")
    assert to_decimal(7) == D("7")


def test_percent_of():
    assert percent_of(Money(D("100"), "USD"), D("18")).amount == D("18.00")


def test_allocate_preserves_total():
    total = Money(D("100.00"), "USD")
    parts = allocate(total, [D(1), D(1), D(1)])
    assert sum(p.amount for p in parts) == D("100.00")


def test_allocate_handles_uneven_split():
    total = Money(D("0.10"), "USD")
    parts = allocate(total, [D(1), D(1), D(1)])
    assert sum(p.amount for p in parts) == D("0.10")
    assert sorted(p.amount for p in parts) == [D("0.03"), D("0.03"), D("0.04")]


def test_allocate_rejects_zero_weights():
    with pytest.raises(ValidationFailed):
        allocate(Money(D("10"), "USD"), [D(0), D(0)])


def test_comparison_operators():
    assert Money(D("5"), "USD") < Money(D("6"), "USD")
    assert Money(D("5"), "USD") == Money(D("5.00"), "USD")

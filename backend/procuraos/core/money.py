"""Money and quantity primitives.

All monetary arithmetic in ProcuraOS goes through :class:`Money`. The rules:

* Values are ``Decimal``, created from strings, never from ``float``.
* Amounts are quantized to the currency's minor unit on *construction*, so a
  value can never carry invisible sub-cent precision into a sum.
* ``+``/``-`` refuse to mix currencies.
* Comparison uses ``Decimal`` semantics, so ``0.1 + 0.2 == 0.3`` holds.

``float`` is banned for money at the boundary: the API layer parses JSON
numbers into ``Decimal`` via ``parse_float=Decimal``-equivalent validators.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

from .errors import ValidationFailed

# ISO-4217 minor units for the currencies the MVP supports. Adding a currency
# means adding its exponent here, deliberately.
CURRENCY_EXPONENTS: dict[str, int] = {
    "USD": 2, "EUR": 2, "GBP": 2, "INR": 2, "AED": 2, "SGD": 2,
    "AUD": 2, "CAD": 2, "CHF": 2, "JPY": 0, "KRW": 0,
}

ZERO = Decimal("0")


def _quantum(exponent: int) -> Decimal:
    return Decimal(1).scaleb(-exponent)


def to_decimal(value: Any, *, field: str = "value") -> Decimal:
    """Coerce a JSON/scalar value into ``Decimal`` without float round-trip.

    ``float`` input is rejected outright rather than converted: ``Decimal(0.1)``
    is 0.1000000000000000055511151231257827, which is exactly the bug this
    module exists to prevent.
    """
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        raise ValidationFailed(f"{field} must be numeric, got bool")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        if text == "":
            raise ValidationFailed(f"{field} must not be empty")
        try:
            return Decimal(text)
        except InvalidOperation as exc:
            raise ValidationFailed(f"{field} is not a valid number: {value!r}") from exc
    if isinstance(value, float):
        raise ValidationFailed(
            f"{field} must be sent as a string or integer, not a JSON float; "
            "floats cannot represent money exactly"
        )
    raise ValidationFailed(f"{field} must be numeric, got {type(value).__name__}")


@dataclass(frozen=True, slots=True)
class Money:
    amount: Decimal
    currency: str

    def __post_init__(self) -> None:
        currency = self.currency.upper().strip()
        if currency not in CURRENCY_EXPONENTS:
            raise ValidationFailed(f"unsupported currency {currency!r}")
        # Re-validate: dataclasses do not run our coercion, so a caller can still
        # smuggle a float in. Money is the last line of defence for arithmetic.
        amount = to_decimal(self.amount, field="amount")
        exponent = CURRENCY_EXPONENTS[currency]
        quantized = amount.quantize(_quantum(exponent), rounding=ROUND_HALF_UP)
        object.__setattr__(self, "currency", currency)
        object.__setattr__(self, "amount", quantized)

    @classmethod
    def of(cls, value: Any, currency: str) -> Money:
        return cls(to_decimal(value, field="amount"), currency)

    @classmethod
    def zero(cls, currency: str) -> Money:
        return cls(Decimal(0), currency)

    def _assert_same_currency(self, other: Money) -> None:
        if self.currency != other.currency:
            raise ValidationFailed(
                f"cannot combine {self.currency} and {other.currency}; convert explicitly first"
            )

    def __add__(self, other: Money) -> Money:
        self._assert_same_currency(other)
        return Money(self.amount + other.amount, self.currency)

    def __sub__(self, other: Money) -> Money:
        self._assert_same_currency(other)
        return Money(self.amount - other.amount, self.currency)

    def __mul__(self, factor: Any) -> Money:
        return Money(self.amount * to_decimal(factor, field="factor"), self.currency)

    def __neg__(self) -> Money:
        return Money(-self.amount, self.currency)

    def __lt__(self, other: Money) -> bool:
        self._assert_same_currency(other)
        return self.amount < other.amount

    def __le__(self, other: Money) -> bool:
        self._assert_same_currency(other)
        return self.amount <= other.amount

    def __gt__(self, other: Money) -> bool:
        self._assert_same_currency(other)
        return self.amount > other.amount

    def __ge__(self, other: Money) -> bool:
        self._assert_same_currency(other)
        return self.amount >= other.amount

    def is_zero(self) -> bool:
        return self.amount == ZERO

    def is_negative(self) -> bool:
        return self.amount < ZERO

    def as_str(self) -> str:
        return f"{self.amount}"

    def __str__(self) -> str:  # pragma: no cover - convenience
        return f"{self.amount} {self.currency}"

    def to_json(self) -> dict[str, str]:
        return {"amount": str(self.amount), "currency": self.currency}


def sum_money(values: list[Money], currency: str) -> Money:
    total = Money.zero(currency)
    for v in values:
        total = total + v
    return total


def percent_of(base: Money, percent: Decimal) -> Money:
    """``percent`` is a percentage (e.g. ``Decimal('18')`` means 18%)."""
    return Money(base.amount * percent / Decimal(100), base.currency)


def allocate(amount: Money, weights: list[Decimal]) -> list[Money]:
    """Split ``amount`` across ``weights`` without losing or inventing cents.

    Uses largest-remainder so the parts always sum exactly to ``amount``.
    Used for apportioning freight across PO lines.
    """
    if not weights:
        raise ValidationFailed("cannot allocate across zero weights")
    if any(w < 0 for w in weights):
        raise ValidationFailed("allocation weights must be non-negative")
    total_weight = sum(weights, ZERO)
    if total_weight == 0:
        raise ValidationFailed("allocation weights must not sum to zero")

    exponent = CURRENCY_EXPONENTS[amount.currency]
    unit = _quantum(exponent)
    total_minor = int((amount.amount / unit).to_integral_value(rounding=ROUND_HALF_UP))

    exact = [Decimal(total_minor) * (w / total_weight) for w in weights]
    floors = [int(v.to_integral_value(rounding="ROUND_FLOOR")) for v in exact]
    remainder = total_minor - sum(floors)

    order = sorted(
        range(len(exact)),
        key=lambda i: (exact[i] - floors[i]),
        reverse=True,
    )
    for i in order[: max(remainder, 0)]:
        floors[i] += 1

    return [Money(Decimal(f) * unit, amount.currency) for f in floors]

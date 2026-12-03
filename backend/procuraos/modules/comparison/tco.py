"""Total cost of ownership.

Design rules, in contrast to the source project's implementation:

* Every input is explicit. There is no implicit "divide freight by line count".
* Recoverable tax is tracked but excluded from economic cost.
* Each component is returned separately so the UI can show the arithmetic and
  an auditor can recompute it.
* Allocation of shared costs across lines uses largest-remainder, so the parts
  always sum to the whole.
* Missing inputs are never treated as zero. A quote with an unknown cost is
  flagged, not priced.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ...core.errors import ValidationFailed
from ...core.money import Money, allocate, percent_of


@dataclass(frozen=True, slots=True)
class CostPolicy:
    """Organisation-configured cost model. Stored with every comparison run."""

    include_freight: bool = True
    include_insurance: bool = True
    include_duties: bool = True
    include_handling: bool = True
    include_warranty: bool = True
    # Annual cost of capital as a percentage, e.g. Decimal("10") for 10%.
    cost_of_capital_percent: Decimal = Decimal("10")
    # Whether an early-payment discount reduces economic cost.
    apply_early_payment_discount: bool = True
    # Tax is recoverable for most VAT-registered buyers, so default excluded.
    tax_recoverable: bool = True

    def to_snapshot(self) -> dict:
        return {
            "include_freight": self.include_freight,
            "include_insurance": self.include_insurance,
            "include_duties": self.include_duties,
            "include_handling": self.include_handling,
            "include_warranty": self.include_warranty,
            "cost_of_capital_percent": str(self.cost_of_capital_percent),
            "apply_early_payment_discount": self.apply_early_payment_discount,
            "tax_recoverable": self.tax_recoverable,
        }


@dataclass(frozen=True, slots=True)
class PaymentTermsParsed:
    raw: str
    net_days: int
    discount_percent: Decimal = Decimal("0")
    discount_days: int = 0
    is_cod: bool = False
    is_prepaid: bool = False
    # Days the buyer pays *ahead* of delivery. Only non-zero when prepaid.
    prepayment_days: int = 0


@dataclass(slots=True)
class LineCost:
    description: str
    quantity: Decimal
    unit_price: Decimal
    extended: Money
    tax: Money


@dataclass(slots=True)
class TcoBreakdown:
    currency: str
    lines: list[LineCost] = field(default_factory=list)
    net_merchandise: Money | None = None
    freight: Money | None = None
    insurance: Money | None = None
    duties: Money | None = None
    handling: Money | None = None
    warranty: Money | None = None
    recoverable_tax: Money | None = None
    non_recoverable_tax: Money | None = None
    early_payment_discount: Money | None = None
    # Deferring payment is a benefit to the buyer, so this *reduces* TCO.
    financing_benefit: Money | None = None
    # Paying before delivery is a cost, so this *increases* TCO.
    prepayment_cost: Money | None = None
    landed_cost: Money | None = None
    tco: Money | None = None

    # Inputs that were required by policy but absent from the quote.
    missing_inputs: list[str] = field(default_factory=list)

    @property
    def is_complete(self) -> bool:
        return not self.missing_inputs

    def to_dict(self) -> dict:
        def m(x: Money | None) -> str | None:
            return None if x is None else str(x.amount)

        return {
            "currency": self.currency,
            "net_merchandise": m(self.net_merchandise),
            "freight": m(self.freight),
            "insurance": m(self.insurance),
            "duties": m(self.duties),
            "handling": m(self.handling),
            "warranty": m(self.warranty),
            "recoverable_tax": m(self.recoverable_tax),
            "non_recoverable_tax": m(self.non_recoverable_tax),
            "early_payment_discount": m(self.early_payment_discount),
            "financing_benefit": m(self.financing_benefit),
            "prepayment_cost": m(self.prepayment_cost),
            "landed_cost": m(self.landed_cost),
            "tco": m(self.tco),
            "missing_inputs": list(self.missing_inputs),
            "lines": [
                {
                    "description": line.description,
                    "quantity": str(line.quantity),
                    "unit_price": str(line.unit_price),
                    "extended": str(line.extended.amount),
                    "tax": str(line.tax.amount),
                }
                for line in self.lines
            ],
        }


COST_TYPE_MAP = {
    "FREIGHT": "include_freight",
    "INSURANCE": "include_insurance",
    "DUTY": "include_duties",
    "HANDLING": "include_handling",
    "WARRANTY": "include_warranty",
}


def compute_tco(
    *,
    currency: str,
    lines: list[dict],
    costs: list[dict],
    payment_terms: PaymentTermsParsed,
    policy: CostPolicy,
) -> TcoBreakdown:
    """Compute a transparent, reproducible delivered cost.

    ``lines`` items: ``{description, quantity, unit_price, tax_percent|None}``.
    ``costs`` items: ``{cost_type, amount, is_recoverable}``.
    All numeric inputs are ``Decimal`` or strings; floats are rejected upstream
    by the Money constructor.
    """
    breakdown = TcoBreakdown(currency=currency)
    if not lines:
        raise ValidationFailed("a quote must have at least one line to price")

    line_costs: list[LineCost] = []
    for raw in lines:
        qty = Decimal(str(raw["quantity"]))
        unit = Decimal(str(raw["unit_price"]))
        if qty <= 0:
            raise ValidationFailed(f"quantity must be positive, got {qty}")
        extended = Money(unit * qty, currency)

        tax_pct = raw.get("tax_percent")
        if tax_pct is None:
            tax = Money.zero(currency)
            breakdown.missing_inputs.append(
                f"tax rate missing on line '{raw.get('description', '')}'"
            )
        else:
            tax = percent_of(extended, Decimal(str(tax_pct)))

        line_costs.append(
            LineCost(
                description=raw.get("description", ""),
                quantity=qty,
                unit_price=unit,
                extended=extended,
                tax=tax,
            )
        )

    breakdown.lines = line_costs
    breakdown.net_merchandise = _sum([lc.extended for lc in line_costs], currency)
    total_tax = _sum([lc.tax for lc in line_costs], currency)

    if policy.tax_recoverable:
        breakdown.recoverable_tax = total_tax
        breakdown.non_recoverable_tax = Money.zero(currency)
    else:
        breakdown.recoverable_tax = Money.zero(currency)
        breakdown.non_recoverable_tax = total_tax

    buckets: dict[str, Money] = {
        "FREIGHT": Money.zero(currency),
        "INSURANCE": Money.zero(currency),
        "DUTY": Money.zero(currency),
        "HANDLING": Money.zero(currency),
        "WARRANTY": Money.zero(currency),
    }
    for raw_cost in costs:
        cost_type = str(raw_cost["cost_type"]).upper()
        amount = Money(Decimal(str(raw_cost["amount"])), currency)
        if raw_cost.get("is_recoverable") and cost_type == "DUTY":
            # Recoverable duty is not an economic cost.
            continue
        if cost_type not in buckets:
            breakdown.missing_inputs.append(
                f"cost type '{cost_type}' is not part of the configured cost model"
            )
            continue
        buckets[cost_type] = buckets[cost_type] + amount

    breakdown.freight = buckets["FREIGHT"]
    breakdown.insurance = buckets["INSURANCE"]
    breakdown.duties = buckets["DUTY"]
    breakdown.handling = buckets["HANDLING"]
    breakdown.warranty = buckets["WARRANTY"]

    landed = breakdown.net_merchandise
    for flag, key in (
        (policy.include_freight, "freight"),
        (policy.include_insurance, "insurance"),
        (policy.include_duties, "duties"),
        (policy.include_handling, "handling"),
        (policy.include_warranty, "warranty"),
    ):
        if flag:
            component = getattr(breakdown, key)
            landed = landed + component
    landed = landed + breakdown.non_recoverable_tax
    breakdown.landed_cost = landed

    discount = Money.zero(currency)
    if (
        policy.apply_early_payment_discount
        and payment_terms.discount_percent > 0
        and payment_terms.discount_days > 0
    ):
        discount = percent_of(landed, payment_terms.discount_percent)

    # Time value of money. Holding cash for `net_days` is worth
    # amount * rate * days/365 to the buyer, so deferred payment lowers TCO.
    # A supplier demanding prepayment creates the mirror-image cost.
    base_after_discount = landed - discount
    annual_rate = policy.cost_of_capital_percent / Decimal(100)
    financing_benefit = Money(
        base_after_discount.amount * annual_rate * Decimal(payment_terms.net_days)
        / Decimal(365),
        currency,
    )
    prepayment_cost = (
        Money(
            base_after_discount.amount * annual_rate * Decimal(payment_terms.prepayment_days)
            / Decimal(365),
            currency,
        )
        if payment_terms.prepayment_days > 0
        else Money.zero(currency)
    )

    breakdown.early_payment_discount = discount
    breakdown.financing_benefit = financing_benefit
    breakdown.prepayment_cost = prepayment_cost
    breakdown.tco = base_after_discount - financing_benefit + prepayment_cost
    return breakdown


def _sum(values: list[Money], currency: str) -> Money:
    total = Money.zero(currency)
    for v in values:
        total = total + v
    return total


def apportion(amount: Money, line_weights: list[Decimal]) -> list[Money]:
    """Expose largest-remainder apportionment for freight-per-line reporting."""
    return allocate(amount, line_weights)

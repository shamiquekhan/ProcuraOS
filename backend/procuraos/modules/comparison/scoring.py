"""Weighted evaluation.

Rules:

* Only **eligible** quotes are scored. Ineligible offers appear in the output
  with ``rank=None`` and an explanation, so the losing reasons are visible.
* Price normalisation is min-max over *eligible* quotes only. This fixes the
  source project's bug where one cheap non-compliant quote compressed every
  compliant quote's price score.
* Every component is a named, inspectable number. There is no opaque LLM score.
* Weights must sum to 100 and are validated, not assumed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ...core.errors import ValidationFailed

COMPONENTS = ("tco", "delivery", "payment_terms", "warranty", "coverage", "evidence")


@dataclass(frozen=True, slots=True)
class ScoringPolicy:
    weights: dict[str, Decimal]
    # Delivery scoring window, in days.
    target_delivery_days: int = 7
    max_delivery_days: int = 90
    # Minimum weighted score to be recommendable at all.
    minimum_score: Decimal = Decimal("0")

    def __post_init__(self) -> None:
        unknown = set(self.weights) - set(COMPONENTS)
        if unknown:
            raise ValidationFailed(f"unknown scoring components: {sorted(unknown)}")
        total = sum(self.weights.values(), Decimal("0"))
        if total != Decimal("100"):
            raise ValidationFailed(
                f"scoring weights must sum to 100, got {total}"
            )
        if any(w < 0 for w in self.weights.values()):
            raise ValidationFailed("scoring weights must be non-negative")
        if self.max_delivery_days <= self.target_delivery_days:
            raise ValidationFailed("max_delivery_days must exceed target_delivery_days")

    def to_snapshot(self) -> dict:
        return {
            "weights": {k: str(v) for k, v in self.weights.items()},
            "target_delivery_days": self.target_delivery_days,
            "max_delivery_days": self.max_delivery_days,
            "minimum_score": str(self.minimum_score),
        }


def delivery_score(days: int | None, policy: ScoringPolicy) -> Decimal | None:
    """100 at or below target, falling quadratically to 0 at the max window."""
    if days is None:
        return None
    if days <= policy.target_delivery_days:
        return Decimal("100")
    span = policy.max_delivery_days - policy.target_delivery_days
    overshoot = Decimal(days - policy.target_delivery_days) / Decimal(span)
    score = Decimal("100") * (Decimal("1") - overshoot * overshoot)
    return max(Decimal("0"), score)


def payment_terms_score(
    net_days: int, discount_percent: Decimal, *, target_net_days: int = 90
) -> Decimal:
    """Longer to pay is better for the buyer, plus a bonus for early-pay discount.

    Saturates at ``target_net_days`` so an absurd 365-day term cannot dominate
    the total score, and so the component stays on the same 0-100 scale as the
    others. This is the buyer's perspective: cash held longer has value, which
    is the same assumption the TCO financing benefit makes.
    """
    capped = min(max(net_days, 0), target_net_days)
    base = (Decimal(capped) / Decimal(target_net_days)) * Decimal("100")
    bonus = discount_percent * Decimal("10")
    return min(Decimal("100"), base + bonus)


def warranty_score(months: int | None, *, target_months: int = 24) -> Decimal | None:
    if months is None:
        return None
    if months >= target_months:
        return Decimal("100")
    return (Decimal(months) / Decimal(target_months)) * Decimal("100")


def coverage_score(covered_lines: int, total_lines: int) -> Decimal:
    if total_lines <= 0:
        return Decimal("0")
    return (Decimal(covered_lines) / Decimal(total_lines)) * Decimal("100")


def evidence_score(verified_requirements: int, total_requirements: int) -> Decimal:
    """How much of the supplier's claim is backed by verified evidence."""
    if total_requirements <= 0:
        return Decimal("100")
    return (Decimal(verified_requirements) / Decimal(total_requirements)) * Decimal("100")


def minmax_price_scores(tcos: list[Decimal]) -> list[Decimal]:
    """100 for the cheapest, 0 for the dearest, linear in between.

    If every eligible quote costs the same, all receive 100 — there is no
    "winner" on price, and the other components decide.
    """
    if not tcos:
        return []
    lo, hi = min(tcos), max(tcos)
    if hi == lo:
        return [Decimal("100") for _ in tcos]
    span = hi - lo
    return [Decimal("100") * (hi - t) / span for t in tcos]


@dataclass(slots=True)
class ScoreInput:
    supplier_id: str
    quote_id: str
    tco: Decimal | None
    delivery_days: int | None
    net_days: int
    discount_percent: Decimal
    warranty_months: int | None
    covered_lines: int
    total_lines: int
    verified_requirements: int
    total_requirements: int


@dataclass(slots=True)
class ScoreResult:
    supplier_id: str
    quote_id: str
    components: dict[str, Decimal | None] = field(default_factory=dict)
    weighted_total: Decimal | None = None
    notes: list[str] = field(default_factory=list)


def score_quotes(
    inputs: list[ScoreInput], policy: ScoringPolicy
) -> list[ScoreResult]:
    """Score a set of already-eligible quotes.

    Inputs must be eligible; this function does not re-check eligibility.
    Callers pass only the survivors of the hard-constraint filter.
    """
    if not inputs:
        return []

    priced = [i for i in inputs if i.tco is not None]
    price_scores = dict(
        zip(
            [i.quote_id for i in priced],
            minmax_price_scores([i.tco for i in priced]),  # type: ignore[misc]
            strict=True,
        )
    )

    results: list[ScoreResult] = []
    for item in inputs:
        components: dict[str, Decimal | None] = {}
        notes: list[str] = []

        if item.tco is None:
            components["tco"] = None
            notes.append("no TCO available; price component excluded")
        else:
            components["tco"] = price_scores[item.quote_id]

        components["delivery"] = delivery_score(item.delivery_days, policy)
        if components["delivery"] is None:
            notes.append("delivery time unknown; delivery component excluded")

        components["payment_terms"] = payment_terms_score(
            item.net_days, item.discount_percent
        )

        components["warranty"] = warranty_score(item.warranty_months)
        if components["warranty"] is None:
            notes.append("warranty unknown; warranty component excluded")

        components["coverage"] = coverage_score(item.covered_lines, item.total_lines)
        components["evidence"] = evidence_score(
            item.verified_requirements, item.total_requirements
        )

        # Renormalise over components that actually have a value, so a missing
        # input dilutes nothing and invents nothing.
        available = {
            k: v for k, v in components.items() if v is not None and k in policy.weights
        }
        weight_sum = sum((policy.weights[k] for k in available), Decimal("0"))
        if weight_sum == 0:
            weighted = None
            notes.append("no scorable components")
        else:
            weighted = sum(
                (available[k] * policy.weights[k] for k in available), Decimal("0")
            ) / weight_sum

        results.append(
            ScoreResult(
                supplier_id=item.supplier_id,
                quote_id=item.quote_id,
                components=components,
                weighted_total=None if weighted is None else weighted.quantize(Decimal("0.01")),
                notes=notes,
            )
        )

    return results


def rank(results: list[ScoreResult], *, minimum: Decimal = Decimal("0")) -> list[ScoreResult]:
    """Attach nothing; return in rank order. Rank is the index + 1.

    Results with no weighted total sort last and are not ranked.
    """
    scored = [r for r in results if r.weighted_total is not None and r.weighted_total >= minimum]
    scored.sort(key=lambda r: r.weighted_total, reverse=True)  # type: ignore[arg-type,return-value]
    return scored

"""Eligibility: hard constraints are filters, never score deductions.

This is the single most important rule carried over from Suproc. A supplier
that fails a mandatory requirement cannot be rescued by a high score
elsewhere. It is excluded, visibly, with a reason.

The corollary, also from Suproc: **unknown is not a pass**. If a mandatory
requirement cannot be verified from evidence, the supplier is not eligible —
it is *unverified*, which routes to human review rather than silently winning.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum


class RequirementKind(StrEnum):
    DELIVERY_DAYS = "DELIVERY_DAYS"
    CAPACITY = "CAPACITY"
    CERTIFICATION = "CERTIFICATION"
    LOCATION = "LOCATION"
    MIN_ORDER_VALUE = "MIN_ORDER_VALUE"
    CURRENCY = "CURRENCY"
    WARRANTY_MONTHS = "WARRANTY_MONTHS"
    SUPPLIER_STATUS = "SUPPLIER_STATUS"


class Verdict(StrEnum):
    PASS = "PASS"
    FAIL = "FAIL"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True, slots=True)
class Requirement:
    kind: RequirementKind
    value: object
    label: str = ""

    def describe(self) -> str:
        return self.label or f"{self.kind.value} = {self.value}"


@dataclass(frozen=True, slots=True)
class ConstraintOutcome:
    requirement: Requirement
    verdict: Verdict
    observed: object | None
    detail: str
    evidence_ref: str | None = None

    @property
    def is_blocking(self) -> bool:
        return self.verdict in (Verdict.FAIL, Verdict.UNKNOWN)


@dataclass(slots=True)
class EligibilityResult:
    eligible: bool
    outcomes: list[ConstraintOutcome] = field(default_factory=list)

    @property
    def exclusions(self) -> list[ConstraintOutcome]:
        return [o for o in self.outcomes if o.is_blocking]

    @property
    def has_unknowns(self) -> bool:
        return any(o.verdict is Verdict.UNKNOWN for o in self.outcomes)

    def summary(self) -> str:
        if self.eligible:
            return "All mandatory requirements verified."
        if self.has_unknowns:
            return (
                "Cannot confirm eligibility: "
                + "; ".join(o.detail for o in self.exclusions)
            )
        return "Excluded: " + "; ".join(o.detail for o in self.exclusions)


@dataclass(frozen=True, slots=True)
class SupplierFacts:
    """The observable facts a constraint is evaluated against.

    Every field is ``None`` when unverified. ``None`` means "we do not know",
    which is materially different from a value that fails the constraint.
    """

    supplier_id: str
    lead_time_days: int | None = None
    capacity_units: int | None = None
    certifications: frozenset[str] = frozenset()
    country: str | None = None
    region: str | None = None
    minimum_order_value: Decimal | None = None
    currency: str | None = None
    warranty_months: int | None = None
    is_active: bool | None = None
    evidence_by_kind: dict[str, str] = field(default_factory=dict)


def _norm(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def _eval(requirement: Requirement, facts: SupplierFacts) -> ConstraintOutcome:
    kind = requirement.kind
    ref = facts.evidence_by_kind.get(kind.value)

    if kind is RequirementKind.DELIVERY_DAYS:
        limit = int(requirement.value)  # type: ignore[arg-type]
        if facts.lead_time_days is None:
            return ConstraintOutcome(
                requirement, Verdict.UNKNOWN, None,
                f"lead time unknown; maximum is {limit} days", ref,
            )
        ok = facts.lead_time_days <= limit
        return ConstraintOutcome(
            requirement, Verdict.PASS if ok else Verdict.FAIL, facts.lead_time_days,
            f"lead time {facts.lead_time_days}d vs maximum {limit}d", ref,
        )

    if kind is RequirementKind.CAPACITY:
        required = int(requirement.value)  # type: ignore[arg-type]
        if facts.capacity_units is None:
            return ConstraintOutcome(
                requirement, Verdict.UNKNOWN, None,
                f"capacity unknown; minimum is {required} units", ref,
            )
        ok = facts.capacity_units >= required
        return ConstraintOutcome(
            requirement, Verdict.PASS if ok else Verdict.FAIL, facts.capacity_units,
            f"capacity {facts.capacity_units} vs minimum {required}", ref,
        )

    if kind is RequirementKind.CERTIFICATION:
        wanted = str(requirement.value)
        have = {_norm(c) for c in facts.certifications}
        if not facts.certifications:
            return ConstraintOutcome(
                requirement, Verdict.UNKNOWN, None,
                f"no certifications on file; '{wanted}' required", ref,
            )
        ok = _norm(wanted) in have
        return ConstraintOutcome(
            requirement, Verdict.PASS if ok else Verdict.FAIL,
            sorted(facts.certifications),
            f"requires '{wanted}'; holds {sorted(facts.certifications)}", ref,
        )

    if kind is RequirementKind.LOCATION:
        wanted = str(requirement.value)
        if facts.region is None and facts.country is None:
            return ConstraintOutcome(
                requirement, Verdict.UNKNOWN, None,
                f"location unknown; '{wanted}' required", ref,
            )
        observed = facts.region or facts.country
        ok = _norm(wanted) in {_norm(facts.region or ""), _norm(facts.country or "")}
        return ConstraintOutcome(
            requirement, Verdict.PASS if ok else Verdict.FAIL, observed,
            f"location '{observed}' vs required '{wanted}'", ref,
        )

    if kind is RequirementKind.MIN_ORDER_VALUE:
        required = Decimal(str(requirement.value))
        if facts.minimum_order_value is None:
            return ConstraintOutcome(
                requirement, Verdict.UNKNOWN, None,
                f"minimum order value unknown; required at most {required}", ref,
            )
        ok = facts.minimum_order_value <= required
        return ConstraintOutcome(
            requirement, Verdict.PASS if ok else Verdict.FAIL,
            facts.minimum_order_value,
            f"supplier minimum {facts.minimum_order_value} vs allowed {required}", ref,
        )

    if kind is RequirementKind.CURRENCY:
        wanted = str(requirement.value).upper()
        if facts.currency is None:
            return ConstraintOutcome(
                requirement, Verdict.UNKNOWN, None,
                f"quoting currency unknown; {wanted} required", ref,
            )
        ok = facts.currency.upper() == wanted
        return ConstraintOutcome(
            requirement, Verdict.PASS if ok else Verdict.FAIL, facts.currency,
            f"supplier quotes in {facts.currency}; {wanted} required", ref,
        )

    if kind is RequirementKind.WARRANTY_MONTHS:
        required = int(requirement.value)  # type: ignore[arg-type]
        if facts.warranty_months is None:
            return ConstraintOutcome(
                requirement, Verdict.UNKNOWN, None,
                f"warranty unknown; minimum {required} months", ref,
            )
        ok = facts.warranty_months >= required
        return ConstraintOutcome(
            requirement, Verdict.PASS if ok else Verdict.FAIL, facts.warranty_months,
            f"warranty {facts.warranty_months}mo vs minimum {required}mo", ref,
        )

    if kind is RequirementKind.SUPPLIER_STATUS:
        if facts.is_active is None:
            return ConstraintOutcome(
                requirement, Verdict.UNKNOWN, None, "supplier status unknown", ref,
            )
        return ConstraintOutcome(
            requirement, Verdict.PASS if facts.is_active else Verdict.FAIL,
            facts.is_active,
            "supplier must be active" if facts.is_active else "supplier is not active",
            ref,
        )

    raise ValueError(f"unhandled requirement kind {kind}")


def evaluate(requirements: list[Requirement], facts: SupplierFacts) -> EligibilityResult:
    """Evaluate every requirement. Eligibility requires *all* to pass.

    Order is preserved so the UI shows constraints in the order the requester
    wrote them.
    """
    outcomes = [_eval(req, facts) for req in requirements]
    return EligibilityResult(
        eligible=all(o.verdict is Verdict.PASS for o in outcomes),
        outcomes=outcomes,
    )


def requirements_from_request_lines(lines: list[dict]) -> list[Requirement]:
    """Translate stored mandatory-requirement dicts into typed requirements.

    Stored shape: ``{"kind": "DELIVERY_DAYS", "value": 21, "label": "..."}``.
    Unknown kinds raise rather than being ignored — a typo must not silently
    drop a mandatory constraint.
    """
    out: list[Requirement] = []
    for raw in lines:
        kind = RequirementKind(raw["kind"])
        out.append(
            Requirement(kind=kind, value=raw["value"], label=raw.get("label", ""))
        )
    return out

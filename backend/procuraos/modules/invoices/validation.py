"""Deterministic invoice validation and matching.

Every finding is a structured :class:`Exception_` with an expected value, an
actual value, the tolerance applied and the evidence that produced it. That is
the difference between "invoice looks wrong" and something a finance reviewer
can act on.

Unlike the source project, "missing field" and "value mismatch" are distinct
outcomes, and arithmetic uses ``Decimal`` with a per-currency tolerance rather
than a hardcoded ``0.05``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from ...core.money import CURRENCY_EXPONENTS, Money


def _fmt(value: Decimal, currency: str) -> str:
    """Format an amount at the currency's precision so findings read consistently."""
    exponent = CURRENCY_EXPONENTS.get(currency.upper(), 2)
    return str(value.quantize(Decimal(1).scaleb(-exponent)))

CENT = Decimal("0.01")


class ExceptionCode(StrEnum):
    MISSING_FIELD = "MISSING_FIELD"
    ARITHMETIC_MISMATCH = "ARITHMETIC_MISMATCH"
    SUBTOTAL_MISMATCH = "SUBTOTAL_MISMATCH"
    INVALID_DATE = "INVALID_DATE"
    SUPPLIER_MISMATCH = "SUPPLIER_MISMATCH"
    CURRENCY_MISMATCH = "CURRENCY_MISMATCH"
    PO_MISSING = "PO_MISSING"
    PO_LINE_UNMATCHED = "PO_LINE_UNMATCHED"
    QUANTITY_EXCEEDS_ORDERED = "QUANTITY_EXCEEDS_ORDERED"
    QUANTITY_EXCEEDS_RECEIVED = "QUANTITY_EXCEEDS_RECEIVED"
    PRICE_VARIANCE = "PRICE_VARIANCE"
    TAX_MISMATCH = "TAX_MISMATCH"
    DUPLICATE_INVOICE_NUMBER = "DUPLICATE_INVOICE_NUMBER"
    DUPLICATE_DOCUMENT = "DUPLICATE_DOCUMENT"
    NEAR_DUPLICATE = "NEAR_DUPLICATE"
    BANK_DETAIL_CHANGE = "BANK_DETAIL_CHANGE"
    OUTLIER_AMOUNT = "OUTLIER_AMOUNT"
    ROUND_NUMBER = "ROUND_NUMBER"
    INSUFFICIENT_HISTORY = "INSUFFICIENT_HISTORY"
    LOW_EXTRACTION_CONFIDENCE = "LOW_EXTRACTION_CONFIDENCE"


class Severity(StrEnum):
    INFO = "INFO"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    BLOCKING = "BLOCKING"


@dataclass(frozen=True, slots=True)
class Exception_:
    code: ExceptionCode
    severity: Severity
    message: str
    expected: str | None = None
    actual: str | None = None
    tolerance: str | None = None
    line_ref: str | None = None
    evidence: str | None = None

    @property
    def blocks_posting(self) -> bool:
        return self.severity in (Severity.HIGH, Severity.BLOCKING)

    @property
    def requires_review(self) -> bool:
        return self.severity in (Severity.MEDIUM, Severity.HIGH, Severity.BLOCKING)

    def to_dict(self) -> dict:
        return {
            "code": self.code.value,
            "severity": self.severity.value,
            "message": self.message,
            "expected": self.expected,
            "actual": self.actual,
            "tolerance": self.tolerance,
            "line_ref": self.line_ref,
            "evidence": self.evidence,
        }


@dataclass(frozen=True, slots=True)
class TolerancePolicy:
    """Per-organisation matching tolerances. Stored with the match result."""

    price_variance_absolute: Decimal = CENT
    price_variance_percent: Decimal = Decimal("0")
    quantity_variance_absolute: Decimal = Decimal("0")
    tax_variance_absolute: Decimal = CENT
    min_extraction_confidence: float = 0.80
    round_number_threshold: Decimal = Decimal("10000")
    outlier_z_threshold: Decimal = Decimal("3.0")
    outlier_min_history: int = 3

    def to_snapshot(self) -> dict:
        return {
            "price_variance_absolute": str(self.price_variance_absolute),
            "price_variance_percent": str(self.price_variance_percent),
            "quantity_variance_absolute": str(self.quantity_variance_absolute),
            "tax_variance_absolute": str(self.tax_variance_absolute),
            "min_extraction_confidence": self.min_extraction_confidence,
            "round_number_threshold": str(self.round_number_threshold),
            "outlier_z_threshold": str(self.outlier_z_threshold),
            "outlier_min_history": self.outlier_min_history,
        }


@dataclass(slots=True)
class InvoiceLineInput:
    description: str
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal
    tax_percent: Decimal | None = None
    position: int = 0


@dataclass(slots=True)
class InvoiceInput:
    invoice_number: str
    currency: str
    invoice_date: object  # date
    due_date: object | None
    subtotal: Decimal
    tax_total: Decimal
    total: Decimal
    lines: list[InvoiceLineInput] = field(default_factory=list)
    extraction_confidence: float | None = None


def validate_arithmetic(
    invoice: InvoiceInput, policy: TolerancePolicy
) -> list[Exception_]:
    """Check internal consistency: lines sum, tax, and total."""
    findings: list[Exception_] = []
    currency = invoice.currency.upper()
    if currency not in CURRENCY_EXPONENTS:
        findings.append(
            Exception_(
                code=ExceptionCode.CURRENCY_MISMATCH,
                severity=Severity.BLOCKING,
                message=f"unsupported currency {currency}",
                actual=currency,
            )
        )
        return findings

    if not invoice.lines:
        findings.append(
            Exception_(
                code=ExceptionCode.MISSING_FIELD,
                severity=Severity.BLOCKING,
                message="invoice has no line items",
            )
        )
        return findings

    line_sum = Money.zero(currency)
    tax_sum = Money.zero(currency)
    for idx, line in enumerate(invoice.lines):
        extended = Money(line.quantity * line.unit_price, currency)
        declared = Money(line.line_total, currency)
        if abs(extended.amount - declared.amount) > policy.price_variance_absolute:
            findings.append(
                Exception_(
                    code=ExceptionCode.ARITHMETIC_MISMATCH,
                    severity=Severity.HIGH,
                    message=(
                        f"line {idx + 1} total does not equal quantity x unit price"
                    ),
                    expected=_fmt(extended.amount, currency),
                    actual=_fmt(declared.amount, currency),
                    tolerance=_fmt(policy.price_variance_absolute, currency),
                    line_ref=str(idx + 1),
                )
            )
        line_sum = line_sum + declared
        if line.tax_percent is not None:
            tax_sum = tax_sum + Money(
                declared.amount * line.tax_percent / Decimal(100), currency
            )

    declared_subtotal = Money(invoice.subtotal, currency)
    if abs(line_sum.amount - declared_subtotal.amount) > policy.price_variance_absolute:
        findings.append(
            Exception_(
                code=ExceptionCode.SUBTOTAL_MISMATCH,
                severity=Severity.HIGH,
                message="declared subtotal differs from the sum of line totals",
                expected=_fmt(line_sum.amount, currency),
                actual=_fmt(declared_subtotal.amount, currency),
                tolerance=_fmt(policy.price_variance_absolute, currency),
            )
        )

    declared_tax = Money(invoice.tax_total, currency)
    if invoice.tax_total != 0 and abs(tax_sum.amount - declared_tax.amount) > policy.tax_variance_absolute:
        findings.append(
            Exception_(
                code=ExceptionCode.TAX_MISMATCH,
                severity=Severity.MEDIUM,
                message="declared tax differs from tax implied by line rates",
                expected=_fmt(tax_sum.amount, currency),
                actual=_fmt(declared_tax.amount, currency),
                tolerance=_fmt(policy.tax_variance_absolute, currency),
            )
        )

    computed_total = declared_subtotal + declared_tax
    declared_total = Money(invoice.total, currency)
    if abs(computed_total.amount - declared_total.amount) > policy.price_variance_absolute:
        findings.append(
            Exception_(
                code=ExceptionCode.ARITHMETIC_MISMATCH,
                severity=Severity.BLOCKING,
                message="subtotal + tax does not equal the declared total",
                expected=_fmt(computed_total.amount, currency),
                actual=_fmt(declared_total.amount, currency),
                tolerance=_fmt(policy.price_variance_absolute, currency),
            )
        )

    return findings


def validate_required_fields(invoice: InvoiceInput) -> list[Exception_]:
    findings: list[Exception_] = []
    for field_name, value in (
        ("invoice_number", invoice.invoice_number),
        ("currency", invoice.currency),
        ("invoice_date", invoice.invoice_date),
    ):
        if value is None or (isinstance(value, str) and not value.strip()):
            findings.append(
                Exception_(
                    code=ExceptionCode.MISSING_FIELD,
                    severity=Severity.BLOCKING,
                    message=f"required field '{field_name}' is missing",
                )
            )
    return findings


def validate_dates(invoice: InvoiceInput, *, today: object) -> list[Exception_]:
    findings: list[Exception_] = []
    inv_date = invoice.invoice_date
    due = invoice.due_date
    if inv_date is not None and inv_date > today:  # type: ignore[operator]
        findings.append(
            Exception_(
                code=ExceptionCode.INVALID_DATE,
                severity=Severity.MEDIUM,
                message="invoice date is in the future",
                actual=str(inv_date),
            )
        )
    if inv_date is not None and due is not None and due < inv_date:  # type: ignore[operator]
        findings.append(
            Exception_(
                code=ExceptionCode.INVALID_DATE,
                severity=Severity.HIGH,
                message="due date is before the invoice date",
                expected=f">= {inv_date}",
                actual=str(due),
            )
        )
    return findings


@dataclass(slots=True)
class PoLineSnapshot:
    position: int
    description: str
    quantity_ordered: Decimal
    unit_price: Decimal
    quantity_received: Decimal
    quantity_invoiced: Decimal


@dataclass(slots=True)
class PoSnapshot:
    po_number: str
    supplier_id: str
    currency: str
    lines: list[PoLineSnapshot] = field(default_factory=list)


@dataclass(slots=True)
class MatchContext:
    invoice: InvoiceInput
    invoice_supplier_id: str
    po: PoSnapshot | None
    policy: TolerancePolicy
    require_receipt: bool = True


def match_to_purchase_order(ctx: MatchContext) -> list[Exception_]:
    """Two-way or three-way match. Returns every finding, not the first."""
    findings: list[Exception_] = []
    invoice = ctx.invoice
    currency = invoice.currency.upper()

    if ctx.po is None:
        findings.append(
            Exception_(
                code=ExceptionCode.PO_MISSING,
                severity=Severity.BLOCKING,
                message="no purchase order is linked to this invoice",
            )
        )
        return findings

    po = ctx.po
    if po.supplier_id != ctx.invoice_supplier_id:
        findings.append(
            Exception_(
                code=ExceptionCode.SUPPLIER_MISMATCH,
                severity=Severity.BLOCKING,
                message="invoice supplier does not match the purchase order supplier",
                expected=po.supplier_id,
                actual=ctx.invoice_supplier_id,
            )
        )
    if po.currency.upper() != invoice.currency.upper():
        findings.append(
            Exception_(
                code=ExceptionCode.CURRENCY_MISMATCH,
                severity=Severity.BLOCKING,
                message="invoice currency differs from the purchase order currency",
                expected=po.currency,
                actual=invoice.currency,
            )
        )

    po_by_position = {line.position: line for line in po.lines}
    matched_positions: set[int] = set()

    for idx, line in enumerate(invoice.lines):
        po_line = po_by_position.get(idx)
        if po_line is None:
            findings.append(
                Exception_(
                    code=ExceptionCode.PO_LINE_UNMATCHED,
                    severity=Severity.HIGH,
                    message=f"invoice line {idx + 1} has no matching PO line",
                    line_ref=str(idx + 1),
                    actual=line.description,
                )
            )
            continue
        matched_positions.add(idx)

        remaining_order = po_line.quantity_ordered - po_line.quantity_invoiced
        if line.quantity > remaining_order + ctx.policy.quantity_variance_absolute:
            findings.append(
                Exception_(
                    code=ExceptionCode.QUANTITY_EXCEEDS_ORDERED,
                    severity=Severity.HIGH,
                    message="invoice quantity exceeds the un-invoiced ordered quantity",
                    expected=_fmt(remaining_order, currency),
                    actual=_fmt(line.quantity, currency),
                    tolerance=_fmt(ctx.policy.quantity_variance_absolute, currency),
                    line_ref=str(idx + 1),
                )
            )

        if ctx.require_receipt:
            eligible = po_line.quantity_received - po_line.quantity_invoiced
            if line.quantity > eligible + ctx.policy.quantity_variance_absolute:
                findings.append(
                    Exception_(
                        code=ExceptionCode.QUANTITY_EXCEEDS_RECEIVED,
                        severity=Severity.HIGH,
                        message=(
                            "invoice quantity exceeds the received, un-invoiced quantity"
                        ),
                        expected=_fmt(eligible, currency),
                        actual=_fmt(line.quantity, currency),
                        tolerance=_fmt(ctx.policy.quantity_variance_absolute, currency),
                        line_ref=str(idx + 1),
                    )
                )

        price_delta = abs(line.unit_price - po_line.unit_price)
        allowed = ctx.policy.price_variance_absolute
        if ctx.policy.price_variance_percent > 0:
            pct_allowed = po_line.unit_price * ctx.policy.price_variance_percent / Decimal(100)
            allowed = max(allowed, pct_allowed)
        if price_delta > allowed:
            findings.append(
                Exception_(
                    code=ExceptionCode.PRICE_VARIANCE,
                    severity=Severity.HIGH,
                    message="invoice unit price differs from the purchase order price",
                    expected=_fmt(po_line.unit_price, currency),
                    actual=_fmt(line.unit_price, currency),
                    tolerance=_fmt(allowed, currency),
                    line_ref=str(idx + 1),
                )
            )

    for position in sorted(set(po_by_position) - matched_positions):
        if position < len(invoice.lines):
            continue
        po_line = po_by_position[position]
        if po_line.quantity_ordered > po_line.quantity_invoiced:
            findings.append(
                Exception_(
                    code=ExceptionCode.PO_LINE_UNMATCHED,
                    severity=Severity.INFO,
                    message=(
                        f"PO line {position + 1} '{po_line.description}' is not on this "
                        "invoice; it may be invoiced separately"
                    ),
                    expected=_fmt(po_line.quantity_ordered, currency),
                    actual=_fmt(po_line.quantity_invoiced, currency),
                    line_ref=str(position + 1),
                )
            )

    return findings


@dataclass(slots=True)
class MatchOutcome:
    findings: list[Exception_]
    match_type: str

    @property
    def has_blocking(self) -> bool:
        return any(f.blocks_posting for f in self.findings)

    @property
    def requires_review(self) -> bool:
        return any(f.requires_review for f in self.findings)

    @property
    def is_clean(self) -> bool:
        return not self.findings

    def to_dict(self) -> dict:
        return {
            "match_type": self.match_type,
            "findings": [f.to_dict() for f in self.findings],
            "has_blocking": self.has_blocking,
            "requires_review": self.requires_review,
        }

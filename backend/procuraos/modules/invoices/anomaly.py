"""Duplicate, outlier and bank-change detection.

Rewritten from ClearLedger with three behavioural fixes:

1. A brand-new bank account for a supplier that already has one on file is
   flagged. First-ever capture is recorded, not silently trusted.
2. Outlier detection reports ``INSUFFICIENT_HISTORY`` explicitly rather than
   passing silently when there are too few prior invoices.
3. Round-number detection is scoped by an amount threshold so it is a weak
   signal on meaningful sums, not noise on every rounded cent.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from .validation import ExceptionCode, Exception_, Severity, TolerancePolicy


@dataclass(frozen=True, slots=True)
class PriorInvoice:
    invoice_number: str
    normalized_number: str
    total: Decimal
    invoice_date: date
    sha256: str | None


def check_duplicates(
    *,
    invoice_number: str,
    normalized_number: str,
    total: Decimal,
    invoice_date: date,
    sha256: str | None,
    prior: list[PriorInvoice],
    near_duplicate_window_days: int = 3,
) -> list[Exception_]:
    findings: list[Exception_] = []

    for p in prior:
        if p.normalized_number == normalized_number:
            findings.append(
                Exception_(
                    code=ExceptionCode.DUPLICATE_INVOICE_NUMBER,
                    severity=Severity.BLOCKING,
                    message=(
                        f"invoice number {invoice_number!r} already exists for this "
                        f"supplier (previous total {p.total})"
                    ),
                    expected=p.invoice_number,
                    actual=invoice_number,
                    evidence=f"prior invoice dated {p.invoice_date}",
                )
            )
            return findings

    if sha256:
        for p in prior:
            if p.sha256 and p.sha256 == sha256:
                findings.append(
                    Exception_(
                        code=ExceptionCode.DUPLICATE_DOCUMENT,
                        severity=Severity.BLOCKING,
                        message="an identical document has already been processed",
                        expected=p.invoice_number,
                        actual=invoice_number,
                        evidence=f"sha256 {sha256[:16]}...",
                    )
                )
                return findings

    for p in prior:
        if abs(p.total - total) <= Decimal("0.01"):
            delta = abs((invoice_date - p.invoice_date).days)
            if delta <= near_duplicate_window_days:
                findings.append(
                    Exception_(
                        code=ExceptionCode.NEAR_DUPLICATE,
                        severity=Severity.MEDIUM,
                        message=(
                            "a different invoice number with the same total exists for "
                            f"this supplier within {delta} day(s)"
                        ),
                        expected=str(p.total),
                        actual=str(total),
                        evidence=f"prior invoice {p.invoice_number} dated {p.invoice_date}",
                    )
                )
                break

    return findings


def check_outlier(
    *,
    total: Decimal,
    history: list[Decimal],
    policy: TolerancePolicy,
) -> list[Exception_]:
    """Z-score against approved history. Insufficient history is reported."""
    if len(history) < policy.outlier_min_history:
        return [
            Exception_(
                code=ExceptionCode.INSUFFICIENT_HISTORY,
                severity=Severity.INFO,
                message=(
                    f"only {len(history)} prior invoice(s); "
                    f"{policy.outlier_min_history} needed for outlier detection"
                ),
                expected=str(policy.outlier_min_history),
                actual=str(len(history)),
            )
        ]

    n = len(history)
    mean = sum(history) / Decimal(n)
    variance = sum(((x - mean) ** 2 for x in history), Decimal("0")) / Decimal(n - 1)
    if variance <= 0:
        return [
            Exception_(
                code=ExceptionCode.INSUFFICIENT_HISTORY,
                severity=Severity.INFO,
                message="prior invoice amounts are identical; no variance to test against",
            )
        ]

    stdev = Decimal(str(math.sqrt(float(variance))))
    z = abs(total - mean) / stdev
    if z > policy.outlier_z_threshold:
        return [
            Exception_(
                code=ExceptionCode.OUTLIER_AMOUNT,
                severity=Severity.HIGH if z > policy.outlier_z_threshold * 2 else Severity.MEDIUM,
                message=(
                    f"invoice total is {z:.2f} standard deviations from this supplier's "
                    "historical average"
                ),
                expected=f"mean {mean:.2f}",
                actual=str(total),
                tolerance=f"z <= {policy.outlier_z_threshold}",
                evidence=f"n={n} prior invoices",
            )
        ]
    return []


def check_bank_detail_change(
    *,
    current_hash: str | None,
    stored_hash: str | None,
    supplier_has_prior_payments: bool,
) -> list[Exception_]:
    """Flag a changed bank account, and also the first one seen after payments."""
    if current_hash is None:
        return []
    if stored_hash is None:
        if supplier_has_prior_payments:
            return [
                Exception_(
                    code=ExceptionCode.BANK_DETAIL_CHANGE,
                    severity=Severity.BLOCKING,
                    message=(
                        "invoice carries bank details but no bank account is on file for a "
                        "supplier with prior payments; verify out of band before paying"
                    ),
                )
            ]
        return []
    if current_hash != stored_hash:
        return [
            Exception_(
                code=ExceptionCode.BANK_DETAIL_CHANGE,
                severity=Severity.BLOCKING,
                message=(
                    "bank account on the invoice differs from the account on file; "
                    "potential payment redirection fraud"
                ),
                expected="hash on file",
                actual="hash on invoice",
            )
        ]
    return []


def check_round_number(
    *, total: Decimal, policy: TolerancePolicy
) -> list[Exception_]:
    """Informational only. Never blocks, never drives a decision."""
    if total < policy.round_number_threshold:
        return []
    if total == total.to_integral_value() and total % Decimal(100) == 0:
        return [
            Exception_(
                code=ExceptionCode.ROUND_NUMBER,
                severity=Severity.INFO,
                message=(
                    f"total is an exact multiple of 100 at {total}; "
                    "worth a glance, not evidence of anything"
                ),
                actual=str(total),
            )
        ]
    return []


def check_extraction_confidence(
    *, confidence: float | None, policy: TolerancePolicy
) -> list[Exception_]:
    if confidence is None:
        return [
            Exception_(
                code=ExceptionCode.LOW_EXTRACTION_CONFIDENCE,
                severity=Severity.MEDIUM,
                message="extraction confidence was not recorded",
            )
        ]
    if confidence < policy.min_extraction_confidence:
        return [
            Exception_(
                code=ExceptionCode.LOW_EXTRACTION_CONFIDENCE,
                severity=Severity.MEDIUM,
                message="extraction confidence is below the review threshold",
                expected=f">= {policy.min_extraction_confidence}",
                actual=f"{confidence:.2f}",
            )
        ]
    return []


def worst_severity(findings: list[Exception_]) -> Severity:
    order = [
        Severity.INFO, Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.BLOCKING,
    ]
    if not findings:
        return Severity.INFO
    return max((f.severity for f in findings), key=order.index)

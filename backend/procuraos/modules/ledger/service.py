"""Ledger posting.

The dangerous part of the source project was that a clean invoice could reach
the ledger without any human approval. Here posting is impossible without an
approval row that is:

* bound to the invoice's current version,
* still valid (not invalidated by a later edit),
* decided by a different user than the one who created the invoice.

Posting is also idempotent: the unique constraint on
``(organization_id, invoice_id, posting_reference)`` means a retry returns the
existing entries instead of double-booking.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from ...core.errors import ApprovalRequired, Conflict, ValidationFailed
from ...core.money import Money
from ...core.state_machines import InvoiceStatus


@dataclass(frozen=True, slots=True)
class PostingLine:
    account_code: str
    description: str
    debit: Money
    credit: Money

    def __post_init__(self) -> None:
        if self.debit.currency != self.credit.currency:
            raise ValidationFailed("debit and credit currencies must match")
        if self.debit.amount < 0 or self.credit.amount < 0:
            raise ValidationFailed("debit and credit must be non-negative")
        if self.debit.amount > 0 and self.credit.amount > 0:
            raise ValidationFailed("a posting line has either a debit or a credit, not both")
        if self.debit.amount == 0 and self.credit.amount == 0:
            raise ValidationFailed("a posting line must have a non-zero amount")


@dataclass(frozen=True, slots=True)
class PostingJournal:
    currency: str
    lines: list[PostingLine]

    def __post_init__(self) -> None:
        if not self.lines:
            raise ValidationFailed("a journal must contain at least one line")
        debits = sum((l.debit.amount for l in self.lines), Decimal("0"))
        credits = sum((l.credit.amount for l in self.lines), Decimal("0"))
        if debits != credits:
            raise ValidationFailed(
                f"journal does not balance: debits {debits} != credits {credits}"
            )

    @property
    def total(self) -> Money:
        return Money(sum((l.debit.amount for l in self.lines), Decimal("0")), self.currency)


def build_expense_journal(
    *,
    currency: str,
    total: Decimal,
    tax: Decimal,
    expense_account: str = "5000",
    tax_account: str = "1400",
    payable_account: str = "2000",
    supplier_name: str,
) -> PostingJournal:
    """Standard purchase journal: expense + recoverable tax against payable."""
    currency = currency.upper()
    total_money = Money(total, currency)
    tax_money = Money(tax, currency)
    if tax_money.amount > total_money.amount:
        raise ValidationFailed("tax cannot exceed the invoice total")
    net = total_money - tax_money

    lines = [
        PostingLine(
            account_code=expense_account,
            description=f"Goods/services received from {supplier_name}",
            debit=net,
            credit=Money.zero(currency),
        ),
        PostingLine(
            account_code=payable_account,
            description=f"Amount payable to {supplier_name}",
            debit=Money.zero(currency),
            credit=total_money,
        ),
    ]
    if not tax_money.is_zero():
        lines.insert(
            1,
            PostingLine(
                account_code=tax_account,
                description="Recoverable input tax",
                debit=tax_money,
                credit=Money.zero(currency),
            ),
        )
    return PostingJournal(currency=currency, lines=lines)


@dataclass(frozen=True, slots=True)
class ApprovalBinding:
    approval_id: uuid.UUID
    object_version: int
    is_valid: bool
    approver_id: uuid.UUID
    decided_at: datetime | None


def assert_postable(
    *,
    status: InvoiceStatus,
    invoice_version: int,
    approval: ApprovalBinding | None,
    invoice_creator_id: uuid.UUID | None,
) -> None:
    """The gate between an approved invoice and the general ledger."""
    if status is InvoiceStatus.POSTED:
        raise Conflict("invoice is already posted to the ledger")
    if status is not InvoiceStatus.APPROVED:
        raise ApprovalRequired(
            f"invoice must be APPROVED before posting; current status is {status.value}"
        )
    if approval is None:
        raise ApprovalRequired("invoice has no approval record")
    if not approval.is_valid:
        raise ApprovalRequired("the approval for this invoice has been invalidated")
    if approval.decided_at is None:
        raise ApprovalRequired("approval has not been decided")
    if approval.object_version != invoice_version:
        raise ApprovalRequired(
            "approval was granted for a different version of this invoice "
            f"(approved v{approval.object_version}, current v{invoice_version})"
        )
    if invoice_creator_id is not None and approval.approver_id == invoice_creator_id:
        raise ApprovalRequired(
            "the invoice creator cannot be its approver (separation of duties)"
        )


def posting_reference(invoice_id: uuid.UUID, version: int) -> str:
    """Deterministic reference, so retries of the same approval collapse."""
    return f"INV-{invoice_id.hex[:12]}-v{version}"


def now() -> datetime:
    return datetime.now(UTC)

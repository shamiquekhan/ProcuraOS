"""Persisting a journal to the ledger, idempotently."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...core.errors import Conflict
from ...core.permissions import Actor, Perm
from ...core.state_machines import ApprovalDecision, InvoiceStatus, transition, INVOICE_TRANSITIONS
from ...db.scoping import get_scoped
from ..audit import service as audit
from ..invoices.models import Approval, Invoice, LedgerEntry
from ..invoices.service import get_invoice
from ..suppliers.models import Supplier
from .service import (
    ApprovalBinding,
    assert_postable,
    build_expense_journal,
    posting_reference,
)


def post_invoice(
    session: Session,
    *,
    actor: Actor,
    invoice_id: uuid.UUID,
    expense_account: str = "5000",
    tax_account: str = "1400",
    payable_account: str = "2000",
) -> list[LedgerEntry]:
    """Post an approved invoice exactly once.

    Idempotency is enforced twice: by an explicit lookup, and by a unique
    constraint on ``(organization_id, invoice_id, posting_reference)`` that
    makes a racing duplicate fail rather than double-book.
    """
    actor.require(Perm.LEDGER_POST)
    invoice = get_scoped(session, Invoice, invoice_id, actor.organization_id, label="invoice")

    approval = session.scalar(
        select(Approval)
        .where(
            Approval.object_type == "Invoice",
            Approval.object_id == invoice.id,
            Approval.decision == ApprovalDecision.APPROVED,
        )
        .order_by(Approval.created_at.desc())
    )

    binding = (
        ApprovalBinding(
            approval_id=approval.id,
            object_version=approval.object_version,
            is_valid=approval.is_valid,
            approver_id=approval.approver_id,
            decided_at=approval.decided_at,
        )
        if approval is not None
        else None
    )

    # Already posted: return the existing entries instead of erroring, so a
    # client retry after a network timeout is safe.
    if invoice.status is InvoiceStatus.POSTED:
        return list(
            session.scalars(
                select(LedgerEntry).where(LedgerEntry.invoice_id == invoice.id)
            )
        )

    creator = invoice.created_by

    assert_postable(
        status=invoice.status,
        invoice_version=invoice.version,
        approval=binding,
        invoice_creator_id=creator,
    )

    supplier = session.get(Supplier, invoice.supplier_id)
    journal = build_expense_journal(
        currency=invoice.currency,
        total=invoice.total,
        tax=invoice.tax_total,
        expense_account=expense_account,
        tax_account=tax_account,
        payable_account=payable_account,
        supplier_name=supplier.legal_name if supplier else str(invoice.supplier_id),
    )

    reference = posting_reference(invoice.id, invoice.version)
    entries: list[LedgerEntry] = []
    posted_at = datetime.now(UTC)
    for line_number, line in enumerate(journal.lines):
        entry = LedgerEntry(
            organization_id=actor.organization_id,
            invoice_id=invoice.id,
            posting_reference=reference,
            line_number=line_number,
            account_code=line.account_code,
            description=line.description,
            debit=line.debit.amount,
            credit=line.credit.amount,
            currency=invoice.currency,
            posted_at=posted_at,
            posted_by=actor.user_id,
            approval_id=binding.approval_id,  # type: ignore[union-attr]
        )
        session.add(entry)
        entries.append(entry)

    transition(INVOICE_TRANSITIONS, invoice.status, InvoiceStatus.POSTED, object_label="invoice")
    invoice.status = InvoiceStatus.POSTED
    invoice.posted_at = posted_at
    invoice.version += 1
    session.flush()

    audit.record(
        session,
        actor=actor,
        action="ledger.posted",
        object_type="Invoice",
        object_id=invoice.id,
        organization_id=actor.organization_id,
        after={
            "posting_reference": reference,
            "entries": len(entries),
            "total": str(invoice.total),
            "currency": invoice.currency,
        },
        metadata={"approval_id": str(binding.approval_id)},  # type: ignore[union-attr]
    )
    return entries


def list_entries(session: Session, *, actor: Actor, invoice_id: uuid.UUID | None = None):
    actor.require(Perm.LEDGER_READ)
    stmt = select(LedgerEntry).where(
        LedgerEntry.organization_id == actor.organization_id
    )
    if invoice_id is not None:
        stmt = stmt.where(LedgerEntry.invoice_id == invoice_id)
    return list(session.scalars(stmt.order_by(LedgerEntry.posted_at.desc())))

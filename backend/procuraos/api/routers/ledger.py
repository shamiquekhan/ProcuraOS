"""Ledger read access and trial balance."""

from __future__ import annotations

import uuid
from collections import defaultdict
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...core.permissions import Actor
from ...modules.ledger import posting
from .. import serializers
from ..deps import current_actor, db_session

router = APIRouter(prefix="/ledger", tags=["ledger"])


@router.get("")
def list_entries(
    invoice_id: uuid.UUID | None = Query(default=None),
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    entries = posting.list_entries(session, actor=actor, invoice_id=invoice_id)
    return {"entries": [serializers.ledger_entry_dict(e) for e in entries]}


@router.get("/trial-balance")
def trial_balance(
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    entries = posting.list_entries(session, actor=actor)
    totals: dict[tuple[str, str], dict[str, Decimal]] = defaultdict(
        lambda: {"debit": Decimal("0"), "credit": Decimal("0")}
    )
    for entry in entries:
        key = (entry.account_code, entry.currency)
        totals[key]["debit"] += entry.debit
        totals[key]["credit"] += entry.credit
    rows = [
        {
            "account_code": account,
            "currency": currency,
            "debit": str(values["debit"]),
            "credit": str(values["credit"]),
            "balance": str(values["debit"] - values["credit"]),
        }
        for (account, currency), values in sorted(totals.items())
    ]
    return {"accounts": rows}

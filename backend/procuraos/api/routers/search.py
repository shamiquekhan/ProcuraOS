"""Permission-aware global search across the procurement record."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ...core.permissions import Actor, Perm
from ...modules.comparison import awards as award_service
from ...modules.invoices import service as invoice_service
from ...modules.purchase_orders import service as order_service
from ...modules.requisitions import service as request_service
from ...modules.sourcing import service as sourcing_service
from ...modules.suppliers import service as supplier_service
from ...modules.suppliers.models import Supplier
from .. import serializers
from ..deps import current_actor, db_session

router = APIRouter(tags=["search"])


def _contains(query: str, *values: object) -> bool:
    return any(query in str(value).lower() for value in values if value)


def _supplier_name(session: Session, supplier_id) -> str | None:
    supplier = session.get(Supplier, supplier_id)
    if supplier is None:
        return None
    return supplier.display_name or supplier.legal_name


def _value(value):
    return serializers.scalar(value)


def _result(
    *,
    kind: str,
    record_id,
    title: str | None,
    subtitle: str | None,
    status,
    created_at,
    amount=None,
    currency: str | None = None,
) -> dict:
    return {
        "type": kind,
        "id": _value(record_id),
        "title": title or "Untitled",
        "subtitle": subtitle,
        "status": _value(status),
        "created_at": _value(created_at),
        "amount": _value(amount),
        "currency": currency,
    }


@router.get("/search")
def search(
    q: str = Query(min_length=1, max_length=120),
    limit: int = Query(default=20, ge=1, le=50),
    actor: Actor = Depends(current_actor),
    session: Session = Depends(db_session, scope="function"),
) -> dict:
    """Search the records the caller is allowed to read.

    There is no cross-organisation path: every service below scopes by the
    actor's organisation and its own read permission. A role without a
    permission simply receives no results from that domain.
    """

    query = " ".join(q.lower().split())
    if len(query) < 2:
        return {"query": q, "results": []}

    results: list[dict] = []

    if actor.has(Perm.REQUEST_READ):
        for request in request_service.list_requests(session, actor=actor):
            if _contains(
                query,
                request.request_number,
                request.title,
                request.department,
                request.justification,
                _value(request.status),
                *[line.description for line in request.lines],
            ):
                results.append(
                    _result(
                        kind="request",
                        record_id=request.id,
                        title=request.title,
                        subtitle=request.request_number,
                        status=request.status,
                        created_at=request.created_at,
                        amount=request.total_estimate,
                        currency=request.currency,
                    )
                )

    if actor.has(Perm.SUPPLIER_READ):
        for supplier in supplier_service.search_suppliers(
            session, actor=actor, query=None, limit=200
        ):
            location = ", ".join(
                part
                for part in (
                    supplier.city or supplier.region,
                    supplier.country,
                )
                if part
            )
            if _contains(
                query,
                supplier.legal_name,
                supplier.display_name,
                location,
                supplier.country,
                supplier.region,
                supplier.city,
                _value(supplier.status),
            ):
                results.append(
                    _result(
                        kind="supplier",
                        record_id=supplier.id,
                        title=supplier.display_name or supplier.legal_name,
                        subtitle=location or "Supplier record",
                        status=supplier.status,
                        created_at=supplier.created_at,
                    )
                )

    if actor.has(Perm.RFQ_READ):
        for rfq in sourcing_service.list_rfqs(session, actor=actor):
            snapshot = rfq.specification_snapshot or {}
            if _contains(
                query,
                rfq.rfq_number,
                snapshot.get("title") if isinstance(snapshot, dict) else None,
                snapshot.get("request_number") if isinstance(snapshot, dict) else None,
                _value(rfq.status),
            ):
                results.append(
                    _result(
                        kind="rfq",
                        record_id=rfq.id,
                        title=rfq.rfq_number,
                        subtitle="Request for quotation",
                        status=rfq.status,
                        created_at=rfq.created_at,
                        amount=None,
                        currency=rfq.currency,
                    )
                )

    if actor.has(Perm.RFQ_READ):
        for award in award_service.list_awards(session, actor=actor):
            supplier = _supplier_name(session, award.supplier_id)
            if _contains(
                query,
                supplier,
                award.rationale,
                award.decision_reason,
                _value(award.decision),
            ):
                results.append(
                    _result(
                        kind="award",
                        # The comparison is the readable record for an award.
                        record_id=award.comparison_run_id,
                        title=supplier or "Award decision",
                        subtitle="Award decision",
                        status=award.decision,
                        created_at=award.created_at,
                    )
                )

    if actor.has(Perm.PO_READ):
        for order in order_service.list_pos(session, actor=actor):
            supplier = _supplier_name(session, order.supplier_id)
            if _contains(
                query,
                order.po_number,
                supplier,
                order.payment_terms,
                _value(order.status),
            ):
                results.append(
                    _result(
                        kind="purchase_order",
                        record_id=order.id,
                        title=order.po_number,
                        subtitle=supplier or "Purchase order",
                        status=order.status,
                        created_at=order.created_at,
                        amount=order.grand_total,
                        currency=order.currency,
                    )
                )

    if actor.has(Perm.INVOICE_READ):
        for invoice in invoice_service.list_invoices(session, actor=actor):
            supplier = _supplier_name(session, invoice.supplier_id)
            if _contains(
                query,
                invoice.invoice_number,
                supplier,
                _value(invoice.status),
            ):
                results.append(
                    _result(
                        kind="invoice",
                        record_id=invoice.id,
                        title=invoice.invoice_number,
                        subtitle=supplier or "Invoice",
                        status=invoice.status,
                        created_at=invoice.created_at,
                        amount=invoice.total,
                        currency=invoice.currency,
                    )
                )

    results.sort(
        key=lambda row: row.get("created_at") or datetime.min.isoformat(),
        reverse=True,
    )
    return {"query": q, "results": results[:limit]}

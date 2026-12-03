"""JSON serialisation of domain objects.

These functions are deliberately explicit: no model is dumped wholesale, so a
new database column never becomes an accidental API field. Money is returned as
a string to preserve precision; the frontend formats it using the currency.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy.orm import Session

from ..modules.comparison.models import AwardDecision, ComparisonResult, ComparisonRun
from ..modules.documents.models import Document
from ..modules.identity.models import Membership, Organization, User
from ..modules.invoices.models import (
    Approval,
    Invoice,
    LedgerEntry,
    MatchResult,
)
from ..modules.purchase_orders.models import (
    GoodsReceipt,
    PurchaseOrder,
)
from ..modules.quotations.models import Quote
from ..modules.requisitions.models import PurchaseRequest
from ..modules.sourcing.models import EvaluationPolicy, RFQ
from ..modules.suppliers.models import Supplier, SupplierContact, SupplierEvidence


def scalar(value):
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    return value


def _clean(data: dict) -> dict:
    return {key: scalar(value) for key, value in data.items()}


def organization_dict(org: Organization) -> dict:
    return _clean(
        {
            "id": org.id,
            "name": org.name,
            "slug": org.slug,
            "default_currency": org.default_currency,
            "timezone": org.timezone,
            "created_at": org.created_at,
        }
    )


def user_dict(user: User) -> dict:
    return _clean(
        {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "is_active": user.is_active,
            "created_at": user.created_at,
        }
    )


def membership_dict(user: User, membership: Membership) -> dict:
    return {
        "user": user_dict(user),
        "role": membership.role.value,
        "is_active": membership.is_active,
    }


def request_line_dict(line) -> dict:
    return _clean(
        {
            "id": line.id,
            "position": line.position,
            "description": line.description,
            "specification": line.specification,
            "quantity": line.quantity,
            "unit": line.unit,
            "category": line.category,
            "mandatory_requirements": line.mandatory_requirements,
            "preferred_attributes": line.preferred_attributes,
            "target_unit_price": line.target_unit_price,
        }
    )


def request_dict(request: PurchaseRequest) -> dict:
    data = _clean(
        {
            "id": request.id,
            "request_number": request.request_number,
            "requester_id": request.requester_id,
            "title": request.title,
            "justification": request.justification,
            "department": request.department,
            "cost_center": request.cost_center,
            "currency": request.currency,
            "required_by": request.required_by,
            "delivery_location": request.delivery_location,
            "total_estimate": request.total_estimate,
            "status": request.status,
            "version": request.version,
            "submitted_at": request.submitted_at,
            "approved_at": request.approved_at,
            "created_at": request.created_at,
        }
    )
    data["lines"] = [request_line_dict(line) for line in request.lines]
    return data


def supplier_dict(supplier: Supplier, *, include_relations: bool = False) -> dict:
    data = _clean(
        {
            "id": supplier.id,
            "legal_name": supplier.legal_name,
            "display_name": supplier.display_name,
            "tax_identifier": supplier.tax_identifier,
            "country": supplier.country,
            "region": supplier.region,
            "city": supplier.city,
            "status": supplier.status,
            "risk_status": supplier.risk_status,
            "typical_lead_time_days": supplier.typical_lead_time_days,
            "capacity_units": supplier.capacity_units,
            "currency": supplier.currency,
            "payment_terms": supplier.payment_terms,
            "minimum_order_value": supplier.minimum_order_value,
            "bank_details_recorded": supplier.bank_account_hash is not None,
            "notes": supplier.notes,
            "created_at": supplier.created_at,
        }
    )
    if include_relations:
        data["contacts"] = [contact_dict(c) for c in supplier.contacts]
        data["evidence"] = [evidence_dict(e) for e in supplier.evidence]
    return data


def contact_dict(contact: SupplierContact) -> dict:
    return _clean(
        {
            "id": contact.id,
            "supplier_id": contact.supplier_id,
            "name": contact.name,
            "email": contact.email,
            "phone": contact.phone,
            "role_title": contact.role_title,
            "is_primary": contact.is_primary,
        }
    )


def evidence_dict(evidence: SupplierEvidence) -> dict:
    return _clean(
        {
            "id": evidence.id,
            "supplier_id": evidence.supplier_id,
            "evidence_type": evidence.evidence_type,
            "observed_value": evidence.observed_value,
            "source_uri": evidence.source_uri,
            "document_id": evidence.document_id,
            "verified_status": evidence.verified_status,
            "confidence": evidence.confidence,
            "valid_until": evidence.valid_until,
            "recorded_by": evidence.recorded_by,
            "created_at": evidence.created_at,
        }
    )


def policy_dict(policy: EvaluationPolicy) -> dict:
    return _clean(
        {
            "id": policy.id,
            "name": policy.name,
            "version": policy.version,
            "currency": policy.currency,
            "weights": policy.weights,
            "thresholds": policy.thresholds,
            "cost_model": policy.cost_model,
            "is_active": policy.is_active,
            "max_lead_time_days": policy.max_lead_time_days,
            "min_order_value": policy.min_order_value,
            "created_at": policy.created_at,
        }
    )


def rfq_dict(session: Session, rfq: RFQ) -> dict:
    data = _clean(
        {
            "id": rfq.id,
            "rfq_number": rfq.rfq_number,
            "request_id": rfq.request_id,
            "response_deadline": rfq.response_deadline,
            "currency": rfq.currency,
            "delivery_location": rfq.delivery_location,
            "required_documents": rfq.required_documents,
            "evaluation_policy_id": rfq.evaluation_policy_id,
            "status": rfq.status,
            "version": rfq.version,
            "created_at": rfq.created_at,
        }
    )
    invitations = []
    for invitation in rfq.invitations:
        supplier = session.get(Supplier, invitation.supplier_id)
        invitations.append(
            _clean(
                {
                    "supplier_id": invitation.supplier_id,
                    "supplier_name": supplier.legal_name if supplier else None,
                    "status": invitation.status,
                    "invited_at": invitation.invited_at,
                    "responded_at": invitation.responded_at,
                }
            )
        )
    data["invitations"] = invitations
    data["specification_snapshot"] = rfq.specification_snapshot
    return data


def quote_line_dict(line) -> dict:
    return _clean(
        {
            "id": line.id,
            "position": line.position,
            "request_line_id": line.request_line_id,
            "item_code": line.item_code,
            "description": line.description,
            "quantity": line.quantity,
            "unit": line.unit,
            "unit_price": line.unit_price,
            "tax_percent": line.tax_percent,
            "line_total": line.line_total,
            "lead_time_days": line.lead_time_days,
            "meets_specification": line.meets_specification,
            "spec_notes": line.spec_notes,
            "provenance": line.provenance,
        }
    )


def quote_cost_dict(cost) -> dict:
    return _clean(
        {
            "id": cost.id,
            "cost_type": cost.cost_type,
            "amount": cost.amount,
            "currency": cost.currency,
            "is_recoverable": cost.is_recoverable,
            "notes": cost.notes,
            "provenance": cost.provenance,
        }
    )


def quote_dict(session: Session, quote: Quote) -> dict:
    supplier = session.get(Supplier, quote.supplier_id)
    data = _clean(
        {
            "id": quote.id,
            "rfq_id": quote.rfq_id,
            "supplier_id": quote.supplier_id,
            "supplier_name": supplier.legal_name if supplier else None,
            "document_id": quote.document_id,
            "version": quote.version,
            "quote_number": quote.quote_number,
            "quote_date": quote.quote_date,
            "valid_until": quote.valid_until,
            "currency": quote.currency,
            "payment_terms": quote.payment_terms,
            "incoterm": quote.incoterm,
            "delivery_days": quote.delivery_days,
            "warranty_months": quote.warranty_months,
            "status": quote.status,
            "extraction_confidence": quote.extraction_confidence,
            "review_notes": quote.review_notes,
            "created_at": quote.created_at,
        }
    )
    data["lines"] = [quote_line_dict(line) for line in quote.lines]
    data["costs"] = [quote_cost_dict(cost) for cost in quote.costs]
    return data


def comparison_result_dict(session: Session, result: ComparisonResult) -> dict:
    supplier = session.get(Supplier, result.supplier_id)
    return _clean(
        {
            "id": result.id,
            "supplier_id": result.supplier_id,
            "supplier_name": supplier.legal_name if supplier else None,
            "quote_id": result.quote_id,
            "eligibility": result.eligibility,
            "exclusions": result.exclusions,
            "quoted_subtotal": result.quoted_subtotal,
            "delivered_cost": result.delivered_cost,
            "financing_cost": result.financing_cost,
            "tco": result.tco,
            "currency": result.currency,
            "cost_breakdown": result.cost_breakdown,
            "weighted_score": result.weighted_score,
            "score_components": result.score_components,
            "rank": result.rank,
            "completeness": result.completeness,
        }
    )


def comparison_run_dict(
    session: Session, run: ComparisonRun, results: list[ComparisonResult] | None = None
) -> dict:
    data = _clean(
        {
            "id": run.id,
            "rfq_id": run.rfq_id,
            "policy_id": run.policy_id,
            "policy_version": run.policy_version,
            "status": run.status,
            "created_by": run.created_by,
            "created_at": run.created_at,
        }
    )
    data["policy_snapshot"] = run.policy_snapshot
    data["quote_version_snapshot"] = run.quote_version_snapshot
    if results is not None:
        data["results"] = [comparison_result_dict(session, r) for r in results]
    return data


def award_dict(session: Session, award: AwardDecision) -> dict:
    supplier = session.get(Supplier, award.supplier_id)
    return _clean(
        {
            "id": award.id,
            "rfq_id": award.rfq_id,
            "comparison_run_id": award.comparison_run_id,
            "supplier_id": award.supplier_id,
            "supplier_name": supplier.legal_name if supplier else None,
            "quote_id": award.quote_id,
            "proposed_by": award.proposed_by,
            "rationale": award.rationale,
            "deviations": award.deviations,
            "decision": award.decision,
            "decided_by": award.decided_by,
            "decided_at": award.decided_at,
            "decision_reason": award.decision_reason,
            "approval_id": award.approval_id,
            "version": award.version,
            "created_at": award.created_at,
        }
    )


def po_line_dict(line) -> dict:
    return _clean(
        {
            "id": line.id,
            "position": line.position,
            "description": line.description,
            "unit": line.unit,
            "quantity_ordered": line.quantity_ordered,
            "unit_price": line.unit_price,
            "tax_percent": line.tax_percent,
            "line_total": line.line_total,
        }
    )


def po_dict(po: PurchaseOrder) -> dict:
    data = _clean(
        {
            "id": po.id,
            "po_number": po.po_number,
            "supplier_id": po.supplier_id,
            "award_decision_id": po.award_decision_id,
            "quote_id": po.quote_id,
            "currency": po.currency,
            "subtotal": po.subtotal,
            "tax_total": po.tax_total,
            "shipping_total": po.shipping_total,
            "grand_total": po.grand_total,
            "delivery_terms": po.delivery_terms,
            "payment_terms": po.payment_terms,
            "expected_delivery": po.expected_delivery,
            "status": po.status,
            "version": po.version,
            "approved_at": po.approved_at,
            "issued_at": po.issued_at,
            "created_at": po.created_at,
        }
    )
    data["lines"] = [po_line_dict(line) for line in po.lines]
    data["terms_snapshot"] = po.terms_snapshot
    return data


def receipt_dict(receipt: GoodsReceipt) -> dict:
    data = _clean(
        {
            "id": receipt.id,
            "receipt_number": receipt.receipt_number,
            "purchase_order_id": receipt.purchase_order_id,
            "received_by": receipt.received_by,
            "received_at": receipt.received_at,
            "location": receipt.location,
            "condition_notes": receipt.condition_notes,
            "delivery_note_document_id": receipt.delivery_note_document_id,
            "created_at": receipt.created_at,
        }
    )
    data["lines"] = [
        _clean(
            {
                "id": line.id,
                "purchase_order_line_id": line.purchase_order_line_id,
                "quantity_received": line.quantity_received,
                "quantity_rejected": line.quantity_rejected,
                "rejection_reason": line.rejection_reason,
            }
        )
        for line in receipt.lines
    ]
    return data


def invoice_line_dict(line) -> dict:
    return _clean(
        {
            "id": line.id,
            "position": line.position,
            "purchase_order_line_id": line.purchase_order_line_id,
            "description": line.description,
            "quantity": line.quantity,
            "unit_price": line.unit_price,
            "tax_percent": line.tax_percent,
            "line_total": line.line_total,
            "provenance": line.provenance,
        }
    )


def match_dict(match: MatchResult) -> dict:
    return _clean(
        {
            "id": match.id,
            "invoice_id": match.invoice_id,
            "purchase_order_id": match.purchase_order_id,
            "match_type": match.match_type,
            "outcome": match.outcome,
            "variances": match.variances,
            "summary": match.summary,
            "created_at": match.created_at,
        }
    )


def invoice_dict(invoice: Invoice) -> dict:
    data = _clean(
        {
            "id": invoice.id,
            "supplier_id": invoice.supplier_id,
            "created_by": invoice.created_by,
            "document_id": invoice.document_id,
            "purchase_order_id": invoice.purchase_order_id,
            "invoice_number": invoice.invoice_number,
            "invoice_date": invoice.invoice_date,
            "due_date": invoice.due_date,
            "currency": invoice.currency,
            "subtotal": invoice.subtotal,
            "tax_total": invoice.tax_total,
            "total": invoice.total,
            "status": invoice.status,
            "version": invoice.version,
            "extraction_confidence": invoice.extraction_confidence,
            "posted_at": invoice.posted_at,
            "created_at": invoice.created_at,
        }
    )
    data["lines"] = [invoice_line_dict(line) for line in invoice.lines]
    data["matches"] = [match_dict(match) for match in invoice.matches]
    return data


def ledger_entry_dict(entry: LedgerEntry) -> dict:
    return _clean(
        {
            "id": entry.id,
            "invoice_id": entry.invoice_id,
            "posting_reference": entry.posting_reference,
            "line_number": entry.line_number,
            "account_code": entry.account_code,
            "description": entry.description,
            "debit": entry.debit,
            "credit": entry.credit,
            "currency": entry.currency,
            "posted_at": entry.posted_at,
            "posted_by": entry.posted_by,
            "approval_id": entry.approval_id,
        }
    )


def approval_dict(approval: Approval) -> dict:
    return _clean(
        {
            "id": approval.id,
            "object_type": approval.object_type,
            "object_id": approval.object_id,
            "object_version": approval.object_version,
            "approver_id": approval.approver_id,
            "decision": approval.decision,
            "reason": approval.reason,
            "decided_at": approval.decided_at,
            "is_valid": approval.is_valid,
            "amount": approval.amount,
            "currency": approval.currency,
        }
    )


def document_dict(document: Document) -> dict:
    return _clean(
        {
            "id": document.id,
            "kind": document.kind,
            "original_filename": document.original_filename,
            "media_type": document.media_type,
            "size_bytes": document.size_bytes,
            "sha256": document.sha256,
            "scan_status": document.scan_status,
            "uploaded_by": document.uploaded_by,
            "created_at": document.created_at,
        }
    )


def audit_event_dict(event) -> dict:
    return _clean(
        {
            "id": event.id,
            "actor_id": event.actor_id,
            "actor_email": event.actor_email,
            "action": event.action,
            "object_type": event.object_type,
            "object_id": event.object_id,
            "before_version": event.before_version,
            "after_version": event.after_version,
            "metadata": event.metadata_json,
            "occurred_at": event.occurred_at,
        }
    )

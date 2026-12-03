"""API request models.

Amounts are parsed as ``Decimal`` at the boundary; nothing financial is ever a
float inside the application.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RegisterIn(ApiModel):
    organization_name: str = Field(min_length=2, max_length=200)
    admin_email: str = Field(min_length=3, max_length=320)
    admin_password: str = Field(min_length=10, max_length=200)
    admin_display_name: str = Field(min_length=1, max_length=200)
    default_currency: str = Field(default="USD", min_length=3, max_length=3)

    @field_validator("admin_email")
    @classmethod
    def _email(cls, value: str) -> str:
        if "@" not in value:
            raise ValueError("a valid email address is required")
        return value.lower()


class LoginIn(ApiModel):
    email: str
    password: str
    organization_id: uuid.UUID | None = None


class MemberIn(ApiModel):
    email: str
    display_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=10, max_length=200)
    role: Literal[
        "REQUESTER", "PROCUREMENT_OFFICER", "APPROVER",
        "RECEIVING_OFFICER", "FINANCE_REVIEWER", "ORG_ADMIN", "AUDITOR",
    ]


class RequestLineIn(ApiModel):
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(gt=0)
    unit: str = "pcs"
    specification: str | None = None
    category: str | None = None
    mandatory_requirements: list[dict] = Field(default_factory=list)
    preferred_attributes: dict = Field(default_factory=dict)
    target_unit_price: Decimal | None = Field(default=None, ge=0)


class RequestIn(ApiModel):
    title: str = Field(min_length=1, max_length=300)
    currency: str = Field(min_length=3, max_length=3)
    lines: list[RequestLineIn] = Field(min_length=1)
    justification: str | None = None
    department: str | None = None
    cost_center: str | None = None
    required_by: date | None = None
    delivery_location: str | None = None
    total_estimate: Decimal | None = Field(default=None, ge=0)


class DecisionIn(ApiModel):
    decision: Literal["APPROVED", "REJECTED"]
    reason: str = Field(min_length=1, max_length=2000)
    expected_version: int | None = None


class SupplierIn(ApiModel):
    legal_name: str = Field(min_length=1, max_length=300)
    display_name: str | None = None
    tax_identifier: str | None = None
    country: str | None = Field(default=None, min_length=2, max_length=2)
    region: str | None = None
    city: str | None = None
    typical_lead_time_days: int | None = Field(default=None, ge=0)
    capacity_units: int | None = Field(default=None, ge=0)
    currency: str = "USD"
    payment_terms: str | None = None
    minimum_order_value: Decimal | None = Field(default=None, ge=0)
    notes: str | None = None


class ContactIn(ApiModel):
    name: str = Field(min_length=1, max_length=200)
    email: str | None = None
    phone: str | None = None
    role_title: str | None = None
    is_primary: bool = False


class EvidenceIn(ApiModel):
    evidence_type: Literal[
        "CERTIFICATION", "CAPACITY", "LOCATION", "FINANCIAL", "INSURANCE",
        "QUALITY", "DELIVERY_HISTORY", "MANUAL_NOTE",
    ]
    observed_value: str = Field(min_length=1)
    source_uri: str | None = None
    document_id: uuid.UUID | None = None
    verified_status: Literal[
        "UNVERIFIED", "SUPPLIER_STATED", "DOCUMENT_VERIFIED",
        "INDEPENDENTLY_VERIFIED", "EXPIRED",
    ] = "UNVERIFIED"
    confidence: float | None = Field(default=None, ge=0, le=1)
    valid_until: date | None = None


class BankDetailsIn(ApiModel):
    account_number: str = Field(min_length=4, max_length=64)


class RFQIn(ApiModel):
    request_id: uuid.UUID
    supplier_ids: list[uuid.UUID] = Field(min_length=1)
    response_deadline: datetime
    required_documents: list[str] = Field(default_factory=list)


class QuoteLineIn(ApiModel):
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(gt=0)
    unit_price: Decimal = Field(ge=0)
    unit: str = "pcs"
    request_line_id: uuid.UUID | None = None
    item_code: str | None = None
    tax_percent: Decimal | None = Field(default=None, ge=0, le=100)
    line_total: Decimal | None = None
    lead_time_days: int | None = Field(default=None, ge=0)
    meets_specification: bool | None = None
    spec_notes: str | None = None
    provenance: dict = Field(default_factory=lambda: {"source": "manual"})


class QuoteCostIn(ApiModel):
    cost_type: Literal[
        "FREIGHT", "INSURANCE", "DUTY", "HANDLING", "INSTALLATION",
        "WARRANTY", "TRAINING", "OTHER",
    ]
    amount: Decimal = Field(ge=0)
    currency: str | None = None
    is_recoverable: bool = False
    notes: str | None = None
    provenance: dict = Field(default_factory=lambda: {"source": "manual"})


class QuoteIn(ApiModel):
    supplier_id: uuid.UUID
    currency: str = Field(min_length=3, max_length=3)
    lines: list[QuoteLineIn] = Field(min_length=1)
    quote_number: str | None = None
    quote_date: date | None = None
    valid_until: date | None = None
    payment_terms: str | None = None
    incoterm: str | None = None
    delivery_days: int | None = Field(default=None, ge=0)
    warranty_months: int | None = Field(default=None, ge=0)
    costs: list[QuoteCostIn] = Field(default_factory=list)
    document_id: uuid.UUID | None = None
    extraction_confidence: float | None = Field(default=None, ge=0, le=1)


class QuoteReviewIn(ApiModel):
    notes: str | None = None


class ComparisonIn(ApiModel):
    policy_id: uuid.UUID | None = None
    quote_ids: list[uuid.UUID] | None = None


class AwardProposalIn(ApiModel):
    supplier_id: uuid.UUID
    rationale: str = Field(min_length=1, max_length=4000)
    deviations: list[str] = Field(default_factory=list)


class PurchaseOrderIn(ApiModel):
    award_id: uuid.UUID


class ReceiptLineIn(ApiModel):
    purchase_order_line_id: uuid.UUID
    quantity_received: Decimal = Field(ge=0)
    quantity_rejected: Decimal = Field(default=Decimal("0"), ge=0)
    rejection_reason: str | None = None


class ReceiptIn(ApiModel):
    lines: list[ReceiptLineIn] = Field(min_length=1)
    received_at: datetime | None = None
    location: str | None = None
    condition_notes: str | None = None
    delivery_note_document_id: uuid.UUID | None = None
    allow_over_receipt: bool = False


class InvoiceLineIn(ApiModel):
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(gt=0)
    unit_price: Decimal = Field(ge=0)
    line_total: Decimal = Field(ge=0)
    tax_percent: Decimal | None = Field(default=None, ge=0, le=100)
    purchase_order_line_id: uuid.UUID | None = None
    provenance: dict = Field(default_factory=lambda: {"source": "manual"})


class InvoiceIn(ApiModel):
    supplier_id: uuid.UUID
    invoice_number: str = Field(min_length=1, max_length=120)
    invoice_date: date
    currency: str = Field(min_length=3, max_length=3)
    lines: list[InvoiceLineIn] = Field(min_length=1)
    subtotal: Decimal = Field(ge=0)
    tax_total: Decimal = Field(ge=0)
    total: Decimal = Field(ge=0)
    due_date: date | None = None
    purchase_order_id: uuid.UUID | None = None
    document_id: uuid.UUID | None = None
    sha256: str | None = None
    bank_account_number: str | None = None
    extraction_confidence: float | None = Field(default=1.0, ge=0, le=1)


class LedgerPostIn(ApiModel):
    expense_account: str = "5000"
    tax_account: str = "1400"
    payable_account: str = "2000"

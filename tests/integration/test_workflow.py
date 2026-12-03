"""End-to-end tests over the HTTP API.

These tests use the same request path a browser would. They are deliberately
assertive about the financial numbers: a workflow that "returns 200" but posts
the wrong amount is worse than one that fails.
"""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import pytest

PASSWORD = "correct-horse-battery"


class Api:
    def __init__(self, client):
        self.client = client
        self.tokens: dict[str, str] = {}

    def headers(self, role: str) -> dict:
        return {"Authorization": f"Bearer {self.tokens[role]}"}

    def get(self, path: str, role: str, **kwargs):
        return self.client.get(path, headers=self.headers(role), **kwargs)

    def post(self, path: str, role: str, **kwargs):
        return self.client.post(path, headers=self.headers(role), **kwargs)

    def register_org(self, name: str, email: str) -> dict:
        response = self.client.post(
            "/api/v1/auth/register",
            json={
                "organization_name": name,
                "admin_email": email,
                "admin_password": PASSWORD,
                "admin_display_name": "Admin",
            },
        )
        assert response.status_code == 201, response.text
        payload = response.json()
        self.tokens["admin"] = payload["access_token"]
        return payload

    def add_user(self, role: str, email: str, role_name: str) -> None:
        response = self.post(
            "/api/v1/auth/users",
            "admin",
            json={
                "email": email,
                "display_name": email.split("@")[0],
                "password": PASSWORD,
                "role": role_name,
            },
        )
        assert response.status_code in (200, 201), response.text

    def login(self, role: str, email: str) -> None:
        response = self.client.post(
            "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
        )
        assert response.status_code == 200, response.text
        self.tokens[role] = response.json()["access_token"]


def create_supplier(api: Api, name: str, *, lead: int, country: str = "DE") -> dict:
    response = api.post(
        "/api/v1/suppliers",
        "procurement",
        json={
            "legal_name": name,
            "country": country,
            "typical_lead_time_days": lead,
            "currency": "USD",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def add_certification(api: Api, supplier_id: str, certificate: str) -> None:
    response = api.post(
        f"/api/v1/suppliers/{supplier_id}/evidence",
        "procurement",
        json={
            "evidence_type": "CERTIFICATION",
            "observed_value": certificate,
            "verified_status": "DOCUMENT_VERIFIED",
            "source_uri": "https://example.com/certificate.pdf",
        },
    )
    assert response.status_code == 201, response.text


@pytest.fixture()
def workspace(api):
    """An organisation with one user per role and approved request."""
    client = Api(api)
    client.register_org("Acme Procurement", "admin@acme.test")
    client.add_user("requester", "requester@acme.test", "REQUESTER")
    client.add_user("procurement", "procurement@acme.test", "PROCUREMENT_OFFICER")
    client.add_user("approver1", "approver1@acme.test", "APPROVER")
    client.add_user("approver2", "approver2@acme.test", "APPROVER")
    client.add_user("receiver", "receiver@acme.test", "RECEIVING_OFFICER")
    client.add_user("finance", "finance@acme.test", "FINANCE_REVIEWER")

    # One approver also holds procurement rights, so the separation-of-duties
    # test can attempt to approve an award they proposed themselves.
    client.add_user("approver1", "approver1@acme.test", "PROCUREMENT_OFFICER")

    for role in ("requester", "procurement", "approver1", "approver2", "receiver", "finance"):
        client.login(role, f"{role}@acme.test")

    return client


def test_full_procurement_to_ledger(workspace: Api):
    api = workspace

    # --- request ---------------------------------------------------------
    response = api.post(
        "/api/v1/requests",
        "requester",
        json={
            "title": "Engineering laptops",
            "currency": "USD",
            "required_by": date.today().isoformat(),
            "justification": "New engineering hires",
            "lines": [
                {
                    "description": "14-inch laptop, 32 GB RAM, 1 TB SSD",
                    "quantity": "10",
                    "unit": "pcs",
                    "mandatory_requirements": [
                        {
                            "kind": "CERTIFICATION",
                            "value": "ISO 9001",
                            "label": "ISO 9001 quality certification",
                        }
                    ],
                }
            ],
        },
    )
    assert response.status_code == 201, response.text
    request = response.json()
    request_line_id = request["lines"][0]["id"]
    request_id = request["id"]

    response = api.post(f"/api/v1/requests/{request_id}/submit", "requester")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "IN_REVIEW"

    response = api.post(
        f"/api/v1/requests/{request_id}/decision",
        "approver1",
        json={"decision": "APPROVED", "reason": "Budget approved"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "APPROVED"

    # --- suppliers and hard-constraint discovery -------------------------
    alpha = create_supplier(api, "Alpha Supply GmbH", lead=5)
    gamma = create_supplier(api, "Gamma Tech AG", lead=3)
    beta = create_supplier(api, "Beta Cheap Ltd", lead=10, country="CN")
    delta = create_supplier(api, "Delta Unknown Ltd", lead=4, country="FR")
    add_certification(api, alpha["id"], "ISO 9001")
    add_certification(api, gamma["id"], "ISO 9001")
    # Beta has no ISO certificate; Delta has no evidence at all. Both must be
    # excluded, and Delta's exclusion must say "unknown", not "fail".

    response = api.post(f"/api/v1/requests/{request_id}/discover", "procurement")
    assert response.status_code == 200, response.text
    discovery = response.json()
    eligible_names = {row["legal_name"] for row in discovery["eligible"]}
    excluded_names = {row["legal_name"] for row in discovery["excluded"]}
    assert eligible_names == {"Alpha Supply GmbH", "Gamma Tech AG"}
    assert {"Beta Cheap Ltd", "Delta Unknown Ltd"} <= excluded_names
    delta_row = next(r for r in discovery["excluded"] if r["legal_name"] == "Delta Unknown Ltd")
    assert delta_row["exclusions"][0]["verdict"] == "UNKNOWN"

    # --- RFQ and quotes ---------------------------------------------------
    response = api.post(
        "/api/v1/rfqs",
        "procurement",
        json={
            "request_id": request_id,
            "supplier_ids": [alpha["id"], beta["id"], gamma["id"]],
            "response_deadline": "2026-12-20T17:00:00+00:00",
        },
    )
    assert response.status_code == 201, response.text
    rfq = response.json()
    rfq_id = rfq["id"]
    assert api.post(f"/api/v1/rfqs/{rfq_id}/open", "procurement").status_code == 200

    def quote(
        supplier: dict,
        *,
        unit_price: str,
        freight: str,
        payment_terms: str,
        delivery_days: int,
        warranty_months: int,
    ):
        response = api.post(
            f"/api/v1/rfqs/{rfq_id}/quotes",
            "procurement",
            json={
                "supplier_id": supplier["id"],
                "currency": "USD",
                "payment_terms": payment_terms,
                "delivery_days": delivery_days,
                "warranty_months": warranty_months,
                "incoterm": "DAP",
                "lines": [
                    {
                        "description": "14-inch laptop, 32 GB RAM, 1 TB SSD",
                        "quantity": "10",
                        "unit_price": unit_price,
                        "request_line_id": request_line_id,
                        "tax_percent": "10",
                        "lead_time_days": delivery_days,
                    }
                ],
                "costs": [
                    {
                        "cost_type": "FREIGHT",
                        "amount": freight,
                        "is_recoverable": False,
                    }
                ],
            },
        )
        assert response.status_code == 201, response.text
        return response.json()

    alpha_quote = quote(
        alpha, unit_price="1000", freight="500", payment_terms="Net 30", delivery_days=5,
        warranty_months=24,
    )
    quote(
        beta, unit_price="900", freight="200", payment_terms="Net 0", delivery_days=10,
        warranty_months=12,
    )
    gamma_quote = quote(
        gamma, unit_price="1100", freight="100", payment_terms="Net 60", delivery_days=3,
        warranty_months=36,
    )

    assert api.post(f"/api/v1/rfqs/{rfq_id}/close", "procurement").status_code == 200

    # --- comparison -------------------------------------------------------
    response = api.post(
        f"/api/v1/rfqs/{rfq_id}/comparisons", "procurement", json={}
    )
    assert response.status_code == 201, response.text
    run = response.json()
    results = {r["supplier_name"]: r for r in run["results"]}
    assert len(results) == 3
    assert results["Beta Cheap Ltd"]["eligibility"] == "INELIGIBLE"
    assert results["Beta Cheap Ltd"]["rank"] is None
    assert results["Alpha Supply GmbH"]["rank"] == 1
    assert results["Gamma Tech AG"]["rank"] == 2
    assert Decimal(results["Alpha Supply GmbH"]["tco"]) < Decimal(
        results["Gamma Tech AG"]["tco"]
    )
    # Tax is recoverable by default, so it must not inflate economic cost.
    assert Decimal(results["Alpha Supply GmbH"]["tco"]) < Decimal("10500")

    # --- award, with separation of duties ---------------------------------
    response = api.post(
        f"/api/v1/comparisons/{run['id']}/awards",
        "approver1",
        json={
            "supplier_id": alpha["id"],
            "rationale": "Best TCO and shortest compliant lead time.",
        },
    )
    assert response.status_code == 201, response.text
    award = response.json()

    response = api.post(
        f"/api/v1/awards/{award['id']}/decision",
        "approver1",
        json={"decision": "APPROVED", "reason": "I approve my own proposal"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "separation_of_duties"

    response = api.post(
        f"/api/v1/awards/{award['id']}/decision",
        "approver2",
        json={"decision": "APPROVED", "reason": "Independent review complete"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["decision"] == "APPROVED"

    # --- purchase order and receipt ---------------------------------------
    response = api.post(
        "/api/v1/purchase-orders", "procurement", json={"award_id": award["id"]}
    )
    assert response.status_code == 201, response.text
    po = response.json()
    assert po["status"] == "APPROVED"
    assert Decimal(po["subtotal"]) == Decimal("10000")
    assert Decimal(po["tax_total"]) == Decimal("1000")
    assert Decimal(po["shipping_total"]) == Decimal("500")
    assert Decimal(po["grand_total"]) == Decimal("11500")

    assert api.post(f"/api/v1/purchase-orders/{po['id']}/issue", "procurement").status_code == 200
    response = api.post(
        f"/api/v1/purchase-orders/{po['id']}/receipts",
        "receiver",
        json={
            "location": "Warehouse A",
            "lines": [
                {
                    "purchase_order_line_id": po["lines"][0]["id"],
                    "quantity_received": "10",
                }
            ],
        },
    )
    assert response.status_code == 201, response.text
    response = api.get(f"/api/v1/purchase-orders/{po['id']}", "receiver")
    assert response.json()["status"] == "FULLY_RECEIVED"

    # --- invoice matching -------------------------------------------------
    response = api.post(
        "/api/v1/invoices",
        "admin",
        json={
            "supplier_id": alpha["id"],
            "invoice_number": "ALPHA-2026-001",
            "invoice_date": date.today().isoformat(),
            "currency": "USD",
            "subtotal": "10000",
            "tax_total": "1000",
            "total": "11000",
            "purchase_order_id": po["id"],
            "extraction_confidence": 1.0,
            "lines": [
                {
                    "description": "14-inch laptop, 32 GB RAM, 1 TB SSD",
                    "quantity": "10",
                    "unit_price": "1000",
                    "tax_percent": "10",
                    "line_total": "10000",
                    "purchase_order_line_id": po["lines"][0]["id"],
                }
            ],
        },
    )
    assert response.status_code == 201, response.text
    invoice = response.json()

    response = api.post(f"/api/v1/invoices/{invoice['id']}/match", "finance")
    assert response.status_code == 200, response.text
    match = response.json()["match"]
    assert match["outcome"] == "MATCHED"
    assert match["match_type"] == "THREE_WAY"

    # Posting before approval must fail even though the match is clean.
    response = api.post(f"/api/v1/invoices/{invoice['id']}/post", "finance", json={})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "approval_required"

    response = api.post(
        f"/api/v1/invoices/{invoice['id']}/decision",
        "approver2",
        json={"decision": "APPROVED", "reason": "Matched three ways"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "APPROVED"

    response = api.post(f"/api/v1/invoices/{invoice['id']}/post", "finance", json={})
    assert response.status_code == 200, response.text
    posting = response.json()
    reference = posting["posting_reference"]
    assert len(posting["entries"]) == 3
    debits = sum(Decimal(e["debit"]) for e in posting["entries"])
    credits = sum(Decimal(e["credit"]) for e in posting["entries"])
    assert debits == credits == Decimal("11000")

    # Retrying the same post returns the same journal, not a second one.
    retry = api.post(f"/api/v1/invoices/{invoice['id']}/post", "finance", json={})
    assert retry.status_code == 200
    assert retry.json()["posting_reference"] == reference
    assert len(retry.json()["entries"]) == 3

    ledger = api.get("/api/v1/ledger", "finance").json()["entries"]
    assert len(ledger) == 3

    trial = api.get("/api/v1/ledger/trial-balance", "finance").json()["accounts"]
    balances = {row["account_code"]: Decimal(row["balance"]) for row in trial}
    assert balances["5000"] == Decimal("10000")
    assert balances["1400"] == Decimal("1000")
    assert balances["2000"] == Decimal("-11000")

    # The audit trail recorded the whole chain.
    events = api.get("/api/v1/audit?limit=200", "approver1").json()["events"]
    actions = {event["action"] for event in events}
    for expected in (
        "request.submitted",
        "request.approved",
        "supplier.created",
        "rfq.created",
        "quote.registered",
        "comparison.completed",
        "award.proposed",
        "award.approved",
        "purchase_order.created",
        "receipt.recorded",
        "invoice.matched",
        "invoice.approved",
        "ledger.posted",
    ):
        assert expected in actions, expected

    # Global search spans the record and respects per-domain permissions.
    found = api.get("/api/v1/search", "procurement", params={"q": "laptop"})
    assert found.status_code == 200, found.text
    assert "request" in {row["type"] for row in found.json()["results"]}

    found = api.get("/api/v1/search", "procurement", params={"q": "Alpha"})
    assert found.status_code == 200, found.text
    types = {row["type"] for row in found.json()["results"]}
    assert {"supplier", "purchase_order", "invoice"}.issubset(types)

    # Finance cannot read RFQs, so an award must not leak through search.
    found = api.get("/api/v1/search", "finance", params={"q": "Alpha"})
    assert found.status_code == 200, found.text
    assert "award" not in {row["type"] for row in found.json()["results"]}

    short = api.get("/api/v1/search", "procurement", params={"q": "a"})
    assert short.status_code == 200
    assert short.json()["results"] == []

    # Duplicate invoice number is rejected at registration, before any match.
    duplicate = api.post(
        "/api/v1/invoices",
        "admin",
        json={
            "supplier_id": alpha["id"],
            "invoice_number": "alpha 2026 001",
            "invoice_date": date.today().isoformat(),
            "currency": "USD",
            "subtotal": "10000",
            "tax_total": "1000",
            "total": "11000",
            "lines": [
                {
                    "description": "Duplicate submission",
                    "quantity": "10",
                    "unit_price": "1000",
                    "tax_percent": "10",
                    "line_total": "10000",
                }
            ],
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"


def test_tenant_isolation(workspace: Api):
    api = workspace
    response = api.post(
        "/api/v1/requests",
        "requester",
        json={
            "title": "Private request",
            "currency": "USD",
            "lines": [{"description": "Thing", "quantity": "1"}],
        },
    )
    request_id = response.json()["id"]

    other = Api(api.client)
    other.register_org("Other Corp", "admin@other.test")
    response = other.get(f"/api/v1/requests/{request_id}", "admin")
    assert response.status_code == 404

    response = api.get("/api/v1/requests", "requester")
    assert len(response.json()["requests"]) == 1
    response = other.get("/api/v1/requests", "admin")
    assert response.json()["requests"] == []


def test_request_approval_requires_a_different_person(workspace: Api):
    api = workspace
    response = api.post(
        "/api/v1/requests",
        "requester",
        json={
            "title": "Self-approved?",
            "currency": "USD",
            "lines": [{"description": "Thing", "quantity": "1"}],
        },
    )
    request_id = response.json()["id"]
    api.post(f"/api/v1/requests/{request_id}/submit", "requester")

    # A procurement officer can read the request but cannot decide it.
    response = api.post(
        f"/api/v1/requests/{request_id}/decision",
        "procurement",
        json={"decision": "APPROVED", "reason": "not my call"},
    )
    assert response.status_code == 403

    # Even an administrator cannot approve their own request.
    response = api.post(
        f"/api/v1/requests/{request_id}/decision",
        "requester",
        json={"decision": "APPROVED", "reason": "mine"},
    )
    assert response.status_code == 403

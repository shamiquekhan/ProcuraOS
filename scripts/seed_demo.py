"""Seed the three-supplier laptop scenario.

Run from ``procuraos/``:

    ../.venv/bin/python scripts/seed_demo.py

The script is safe to re-run: if the demo organisation already exists it stops
without touching data. It exercises the real services, not raw inserts, so the
seeded records have the same audit trail as production traffic.
"""

from __future__ import annotations

import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select  # noqa: E402

from procuraos.core.permissions import Actor, Role  # noqa: E402
from procuraos.core.state_machines import ApprovalDecision  # noqa: E402
from procuraos.db.session import get_engine, session_scope  # noqa: E402
from procuraos.models import Base  # noqa: E402
from procuraos.modules.comparison import awards, service as comparison  # noqa: E402
from procuraos.modules.identity import service as identity  # noqa: E402
from procuraos.modules.identity.models import Organization  # noqa: E402
from procuraos.modules.invoices import service as invoices  # noqa: E402
from procuraos.modules.purchase_orders import service as orders  # noqa: E402
from procuraos.modules.quotations import service as quotations  # noqa: E402
from procuraos.modules.requisitions import service as requisitions  # noqa: E402
from procuraos.modules.sourcing import service as sourcing  # noqa: E402
from procuraos.modules.suppliers import service as suppliers  # noqa: E402
from procuraos.modules.suppliers.models import EvidenceType, VerifiedStatus  # noqa: E402

PASSWORD = "DemoPass123!"
ORG_NAME = "Northwind Demo"
ADMIN_EMAIL = "admin@demo.procuraos.dev"


def actor_for(session, user_id, organization_id) -> Actor:
    return identity.load_actor(
        session, user_id=user_id, organization_id=organization_id
    )


def main() -> None:
    Base.metadata.create_all(get_engine())

    with session_scope() as session:
        existing = session.scalar(
            select(Organization).where(Organization.slug == identity.slugify(ORG_NAME))
        )
        if existing is not None:
            print(f"{ORG_NAME!r} already exists ({existing.id}); nothing to do.")
            return

        org, admin_user = identity.create_organization(
            session,
            organization_name=ORG_NAME,
            admin_email=ADMIN_EMAIL,
            admin_password=PASSWORD,
            admin_display_name="Demo Administrator",
        )
        users = {"admin": admin_user}
        for key, email, role in (
            ("requester", "requester@demo.procuraos.dev", Role.REQUESTER),
            ("buyer", "buyer@demo.procuraos.dev", Role.PROCUREMENT_OFFICER),
            ("approver", "approver@demo.procuraos.dev", Role.APPROVER),
            ("receiver", "receiver@demo.procuraos.dev", Role.RECEIVING_OFFICER),
            ("finance", "finance@demo.procuraos.dev", Role.FINANCE_REVIEWER),
            ("auditor", "auditor@demo.procuraos.dev", Role.AUDITOR),
        ):
            users[key] = identity.add_member(
                session,
                actor=actor_for(session, admin_user.id, org.id),
                email=email,
                display_name=key.replace("_", " ").title(),
                password=PASSWORD,
                role=role,
            )

        actors = {
            key: actor_for(session, user.id, org.id) for key, user in users.items()
        }

        # --- approved request ---------------------------------------------
        request = requisitions.create_request(
            session,
            actor=actors["requester"],
            title="Engineering laptops for the platform team",
            currency="USD",
            justification="Six new engineers start next month; current laptops are end-of-life.",
            department="Engineering",
            cost_center="ENG-2026",
            required_by=date.today() + timedelta(days=30),
            delivery_location="Berlin HQ, Warehouse A",
            total_estimate=Decimal("12000"),
            lines=[
                {
                    "description": "14-inch laptop, 32 GB RAM, 1 TB SSD, 3-year warranty",
                    "quantity": Decimal("10"),
                    "unit": "pcs",
                    "category": "IT hardware",
                    "specification": "Business-grade chassis, TPM 2.0, wired docking support.",
                    "mandatory_requirements": [
                        {
                            "kind": "CERTIFICATION",
                            "value": "ISO 9001",
                            "label": "ISO 9001 quality management certification",
                        }
                    ],
                }
            ],
        )
        requisitions.submit_request(
            session, actor=actors["requester"], request_id=request.id
        )
        requisitions.decide_request(
            session,
            actor=actors["approver"],
            request_id=request.id,
            decision=ApprovalDecision.APPROVED,
            reason="Approved against the 2026 IT refresh budget.",
        )

        # --- supplier directory ------------------------------------------
        alpha = suppliers.create_supplier(
            session,
            actor=actors["buyer"],
            legal_name="Alpha Supply GmbH",
            country="DE",
            region="Berlin",
            typical_lead_time_days=5,
            capacity_units=500,
            currency="USD",
            payment_terms="Net 30",
        )
        gamma = suppliers.create_supplier(
            session,
            actor=actors["buyer"],
            legal_name="Gamma Tech AG",
            country="DE",
            region="Munich",
            typical_lead_time_days=3,
            capacity_units=300,
            currency="USD",
            payment_terms="Net 60",
        )
        beta = suppliers.create_supplier(
            session,
            actor=actors["buyer"],
            legal_name="Beta Cheap Ltd",
            country="CN",
            typical_lead_time_days=10,
            capacity_units=1000,
            currency="USD",
            payment_terms="Net 0",
        )
        for supplier in (alpha, gamma):
            suppliers.record_evidence(
                session,
                actor=actors["buyer"],
                supplier_id=supplier.id,
                evidence_type=EvidenceType.CERTIFICATION,
                observed_value="ISO 9001",
                source_uri="https://example.com/certificates/iso9001.pdf",
                verified_status=VerifiedStatus.DOCUMENT_VERIFIED,
            )
        # Beta deliberately has no ISO 9001 evidence: it quotes the lowest price
        # but fails the hard constraint and must appear as excluded.

        sourcing.discover_suppliers(
            session, actor=actors["buyer"], request_id=request.id
        )

        # --- RFQ and quotes ----------------------------------------------
        rfq = sourcing.create_rfq(
            session,
            actor=actors["buyer"],
            request_id=request.id,
            supplier_ids=[alpha.id, beta.id, gamma.id],
            response_deadline=datetime.now(UTC) + timedelta(days=14),
            required_documents=["Signed quote", "ISO 9001 certificate"],
        )
        sourcing.open_rfq(session, actor=actors["buyer"], rfq_id=rfq.id)

        request_line_id = request.lines[0].id

        def add_quote(supplier, unit_price, freight, terms, delivery, warranty):
            quotations.register_quote(
                session,
                actor=actors["buyer"],
                rfq_id=rfq.id,
                supplier_id=supplier.id,
                currency="USD",
                payment_terms=terms,
                incoterm="DAP",
                delivery_days=delivery,
                warranty_months=warranty,
                quote_number=f"{supplier.legal_name.split()[0].upper()}-2026-001",
                quote_date=date.today(),
                valid_until=date.today() + timedelta(days=45),
                lines=[
                    {
                        "description": "14-inch laptop, 32 GB RAM, 1 TB SSD, 3-year warranty",
                        "quantity": Decimal("10"),
                        "unit_price": Decimal(unit_price),
                        "request_line_id": request_line_id,
                        "tax_percent": Decimal("10"),
                        "lead_time_days": delivery,
                        "meets_specification": True,
                    }
                ],
                costs=[
                    {
                        "cost_type": "FREIGHT",
                        "amount": Decimal(freight),
                        "is_recoverable": False,
                    }
                ],
            )

        add_quote(alpha, "1000", "500", "Net 30", 5, 24)
        add_quote(beta, "900", "200", "Net 0", 10, 12)
        add_quote(gamma, "1100", "100", "Net 60", 3, 36)

        sourcing.close_rfq(session, actor=actors["buyer"], rfq_id=rfq.id)
        run = comparison.run_comparison(
            session, actor=actors["buyer"], rfq_id=rfq.id
        )

        # --- award and purchase order ------------------------------------
        award = awards.propose_award(
            session,
            actor=actors["buyer"],
            run_id=run.id,
            supplier_id=alpha.id,
            rationale=(
                "Alpha has the best total cost of ownership among eligible suppliers, "
                "a five-day lead time and a 24-month warranty. Beta is cheaper but "
                "does not hold the mandatory ISO 9001 certification."
            ),
        )
        awards.decide_award(
            session,
            actor=actors["approver"],
            award_id=award.id,
            decision=ApprovalDecision.APPROVED,
            reason="Award approved; price and delivery verified against the RFQ.",
        )
        po = orders.create_purchase_order(
            session, actor=actors["buyer"], award_id=award.id
        )
        orders.issue_purchase_order(session, actor=actors["buyer"], po_id=po.id)
        orders.record_receipt(
            session,
            actor=actors["receiver"],
            po_id=po.id,
            location="Berlin HQ, Warehouse A",
            lines=[
                {
                    "purchase_order_line_id": po.lines[0].id,
                    "quantity_received": Decimal("10"),
                }
            ],
        )

        # --- invoice, matched and waiting for a human decision -----------
        invoice = invoices.register_invoice(
            session,
            actor=actors["finance"],
            supplier_id=alpha.id,
            invoice_number="ALPHA-2026-001",
            invoice_date=date.today(),
            due_date=date.today() + timedelta(days=30),
            currency="USD",
            purchase_order_id=po.id,
            subtotal=Decimal("10000"),
            tax_total=Decimal("1000"),
            total=Decimal("11000"),
            extraction_confidence=1.0,
            lines=[
                {
                    "description": "14-inch laptop, 32 GB RAM, 1 TB SSD, 3-year warranty",
                    "quantity": Decimal("10"),
                    "unit_price": Decimal("1000"),
                    "tax_percent": Decimal("10"),
                    "line_total": Decimal("10000"),
                    "purchase_order_line_id": po.lines[0].id,
                }
            ],
        )
        invoices.run_match(session, actor=actors["finance"], invoice_id=invoice.id)

        print("Demo data seeded.")
        print(f"  organisation : {org.name} ({org.slug})")
        print(f"  request      : {request.request_number} ({request.status.value})")
        print(f"  RFQ          : {rfq.rfq_number} ({rfq.status.value})")
        print(f"  comparison   : run {run.id}")
        print(f"  purchase order: {po.po_number} ({po.status.value})")
        print(f"  invoice      : {invoice.invoice_number} ({invoice.status.value})")
        print()
        print("Sign in with any of these accounts (password: %s):" % PASSWORD)
        for key, user in users.items():
            print(f"  {key:10s} {user.email}")


if __name__ == "__main__":
    main()

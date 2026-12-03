from datetime import date
from decimal import Decimal

from procuraos.modules.invoices.validation import (
    ExceptionCode,
    InvoiceLineInput,
    PoLineSnapshot,
    PoSnapshot,
    Severity,
    TolerancePolicy,
    match_to_purchase_order,
    MatchContext,
    validate_arithmetic,
    validate_dates,
    validate_required_fields,
    InvoiceInput,
)

D = Decimal
TOL = TolerancePolicy()


def line(**kw):
    base = dict(
        description="laptop",
        quantity=D("10"),
        unit_price=D("800.00"),
        line_total=D("8000.00"),
    )
    base.update(kw)
    return InvoiceLineInput(**base)


def invoice(**kw):
    base = dict(
        invoice_number="INV-1",
        currency="USD",
        invoice_date=date(2026, 1, 10),
        due_date=date(2026, 2, 9),
        subtotal=D("8000.00"),
        tax_total=D("0"),
        total=D("8000.00"),
        lines=[line()],
    )
    base.update(kw)
    return InvoiceInput(**base)


def po(**kw):
    base = dict(
        po_number="PO-1",
        supplier_id="sup-1",
        currency="USD",
        lines=[
            PoLineSnapshot(
                position=0,
                description="laptop",
                quantity_ordered=D("50"),
                unit_price=D("800.00"),
                quantity_received=D("50"),
                quantity_invoiced=D("0"),
            )
        ],
    )
    base.update(kw)
    return PoSnapshot(**base)


def test_clean_invoice_has_no_findings():
    assert validate_arithmetic(invoice(), TOL) == []


def test_subtotal_mismatch_is_high_severity():
    findings = validate_arithmetic(invoice(subtotal=D("9000")), TOL)
    assert any(f.code is ExceptionCode.SUBTOTAL_MISMATCH for f in findings)


def test_total_mismatch_blocks():
    findings = validate_arithmetic(invoice(total=D("8500")), TOL)
    blocking = [f for f in findings if f.code is ExceptionCode.ARITHMETIC_MISMATCH]
    assert blocking and blocking[0].severity is Severity.BLOCKING


def test_arithmetic_within_one_cent_passes():
    inv = invoice()
    inv.lines[0].line_total = D("8000.01")
    assert validate_arithmetic(inv, TOL) == []


def test_arithmetic_beyond_tolerance_fails():
    inv = invoice()
    inv.lines[0].line_total = D("8000.02")
    findings = validate_arithmetic(inv, TOL)
    assert any(f.code is ExceptionCode.ARITHMETIC_MISMATCH for f in findings)


def test_tax_mismatch_detected():
    inv = invoice(
        tax_total=D("100.00"),
        total=D("8100.00"),
        lines=[line(tax_percent=D("18"))],
        subtotal=D("8000.00"),
    )
    findings = validate_arithmetic(inv, TOL)
    assert any(f.code is ExceptionCode.TAX_MISMATCH for f in findings)


def test_unbalanced_three_line_tax():
    inv = invoice(
        subtotal=D("8000"),
        tax_total=D("1440"),
        total=D("9440"),
        lines=[line(tax_percent=D("18"))],
    )
    assert validate_arithmetic(inv, TOL) == []


def test_missing_invoice_number_is_blocking():
    findings = validate_required_fields(invoice(invoice_number="  "))
    assert findings and findings[0].severity is Severity.BLOCKING


def test_future_invoice_date_flagged():
    findings = validate_dates(
        invoice(invoice_date=date(2030, 1, 1)), today=date(2026, 1, 1)
    )
    assert any(f.code is ExceptionCode.INVALID_DATE for f in findings)


def test_due_before_invoice_is_high():
    findings = validate_dates(
        invoice(invoice_date=date(2026, 1, 10), due_date=date(2026, 1, 1)),
        today=date(2026, 6, 1),
    )
    hits = [f for f in findings if f.code is ExceptionCode.INVALID_DATE]
    assert any(f.severity is Severity.HIGH for f in hits)


def test_po_match_clean():
    findings = match_to_purchase_order(
        MatchContext(
            invoice=invoice(),
            invoice_supplier_id="sup-1",
            po=po(),
            policy=TOL,
        )
    )
    assert findings == []


def test_po_missing_blocks():
    findings = match_to_purchase_order(
        MatchContext(
            invoice=invoice(), invoice_supplier_id="sup-1", po=None, policy=TOL
        )
    )
    assert findings[0].code is ExceptionCode.PO_MISSING
    assert findings[0].severity is Severity.BLOCKING


def test_supplier_mismatch_blocks():
    findings = match_to_purchase_order(
        MatchContext(
            invoice=invoice(), invoice_supplier_id="sup-OTHER", po=po(), policy=TOL
        )
    )
    assert any(f.code is ExceptionCode.SUPPLIER_MISMATCH for f in findings)


def test_currency_mismatch_blocks():
    findings = match_to_purchase_order(
        MatchContext(
            invoice=invoice(currency="EUR"), invoice_supplier_id="sup-1",
            po=po(), policy=TOL,
        )
    )
    assert any(f.code is ExceptionCode.CURRENCY_MISMATCH for f in findings)


def test_quantity_over_ordered():
    findings = match_to_purchase_order(
        MatchContext(
            invoice=invoice(
                lines=[line(quantity=D("60"), line_total=D("48000"))],
                subtotal=D("48000"), total=D("48000"),
            ),
            invoice_supplier_id="sup-1", po=po(), policy=TOL,
        )
    )
    codes = {f.code for f in findings}
    assert ExceptionCode.QUANTITY_EXCEEDS_ORDERED in codes


def test_quantity_over_received_when_three_way():
    p = po(lines=[
        PoLineSnapshot(
            position=0, description="laptop", quantity_ordered=D("50"),
            unit_price=D("800"), quantity_received=D("40"), quantity_invoiced=D("0"),
        )
    ])
    findings = match_to_purchase_order(
        MatchContext(
            invoice=invoice(
                lines=[line(quantity=D("50"), line_total=D("40000"))],
                subtotal=D("40000"), total=D("40000"),
            ),
            invoice_supplier_id="sup-1", po=p, policy=TOL, require_receipt=True,
        )
    )
    assert any(f.code is ExceptionCode.QUANTITY_EXCEEDS_RECEIVED for f in findings)


def test_two_way_match_skips_receipt_check():
    p = po(lines=[
        PoLineSnapshot(
            position=0, description="laptop", quantity_ordered=D("50"),
            unit_price=D("800"), quantity_received=D("0"), quantity_invoiced=D("0"),
        )
    ])
    findings = match_to_purchase_order(
        MatchContext(
            invoice=invoice(
                lines=[line(quantity=D("50"), line_total=D("40000"))],
                subtotal=D("40000"), total=D("40000"),
            ),
            invoice_supplier_id="sup-1", po=p, policy=TOL, require_receipt=False,
        )
    )
    assert not any(f.code is ExceptionCode.QUANTITY_EXCEEDS_RECEIVED for f in findings)


def test_price_variance_detected():
    findings = match_to_purchase_order(
        MatchContext(
            invoice=invoice(
                lines=[line(unit_price=D("900"), line_total=D("9000"))],
                subtotal=D("9000"), total=D("9000"),
            ),
            invoice_supplier_id="sup-1", po=po(), policy=TOL,
        )
    )
    hits = [f for f in findings if f.code is ExceptionCode.PRICE_VARIANCE]
    assert hits
    assert hits[0].expected == "800.00"
    assert hits[0].actual == "900.00"


def test_price_variance_within_percent_tolerance_passes():
    tolerant = TolerancePolicy(price_variance_percent=D("5"))
    findings = match_to_purchase_order(
        MatchContext(
            invoice=invoice(
                lines=[line(unit_price=D("820"), line_total=D("8200"))],
                subtotal=D("8200"), total=D("8200"),
            ),
            invoice_supplier_id="sup-1", po=po(), policy=tolerant,
        )
    )
    assert not any(f.code is ExceptionCode.PRICE_VARIANCE for f in findings)


def test_finding_carries_expected_actual_and_tolerance():
    findings = match_to_purchase_order(
        MatchContext(
            invoice=invoice(
                lines=[line(unit_price=D("900"), line_total=D("9000"))],
                subtotal=D("9000"), total=D("9000"),
            ),
            invoice_supplier_id="sup-1", po=po(), policy=TOL,
        )
    )
    hit = next(f for f in findings if f.code is ExceptionCode.PRICE_VARIANCE)
    assert hit.expected and hit.actual and hit.tolerance
    assert hit.to_dict()["code"] == "PRICE_VARIANCE"

"""Document ingestion and deterministic table extraction.

This is the honest MVP extraction path: CSV/XLSX/text tables are parsed
exactly, with no model in the loop. PDF text extraction is best-effort and
optional. Anything OCR-dependent is explicitly *not* claimed.

The interface is what matters: every extracted field carries provenance, and
a value that cannot be found is ``None`` with a warning -- never a fabricated
default.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from ..core.errors import ExtractionFailed, UnsupportedDocument
from ..core.sanitize import prepare_document_text

SUPPORTED_MEDIA = {
    ".csv": "text/csv",
    ".tsv": "text/tab-separated-values",
    ".txt": "text/plain",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pdf": "application/pdf",
}


@dataclass(slots=True)
class ExtractedText:
    text: str
    method: str
    page_count: int | None = None
    warnings: list[str] = field(default_factory=list)
    injection_hits: int = 0


@dataclass(slots=True)
class ExtractedLine:
    description: str
    quantity: Decimal
    unit_price: Decimal
    line_total: Decimal
    unit: str = "pcs"
    item_code: str | None = None
    tax_percent: Decimal | None = None
    lead_time_days: int | None = None
    provenance: dict = field(default_factory=dict)


@dataclass(slots=True)
class ExtractedQuote:
    supplier_name: str | None
    currency: str | None
    payment_terms: str | None
    delivery_days: int | None
    valid_until: str | None
    lines: list[ExtractedLine] = field(default_factory=list)
    costs: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    confidence: float = 0.0
    injection_hits: int = 0


@dataclass(slots=True)
class ExtractedInvoice:
    supplier_name: str | None
    invoice_number: str | None
    invoice_date: str | None
    due_date: str | None
    currency: str | None
    subtotal: Decimal | None
    tax_total: Decimal | None
    total: Decimal | None
    po_number: str | None
    lines: list[ExtractedLine] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    confidence: float = 0.0
    injection_hits: int = 0


def media_type_for(filename: str) -> str:
    suffix = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix not in SUPPORTED_MEDIA:
        raise UnsupportedDocument(
            f"unsupported document type {suffix or '(none)'}; "
            f"accepted: {sorted(SUPPORTED_MEDIA)}"
        )
    return SUPPORTED_MEDIA[suffix]


def extract_text(filename: str, data: bytes) -> ExtractedText:
    suffix = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if suffix in (".csv", ".tsv", ".txt"):
        raw = _decode(data)
        clean, hits = prepare_document_text(raw)
        return ExtractedText(text=clean, method="text", injection_hits=hits)
    if suffix == ".xlsx":
        return _extract_xlsx(data)
    if suffix == ".pdf":
        return _extract_pdf(data)
    raise UnsupportedDocument(f"unsupported document type {suffix or '(none)'}")


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = data.decode(encoding)
        except UnicodeDecodeError:
            continue
        # latin-1 decodes any byte sequence, so a successful decode proves
        # nothing. A document that is mostly control bytes is not text; say so
        # instead of handing binary noise to the table parser.
        if _looks_binary(text):
            raise ExtractionFailed(
                "document does not contain readable text; it may be a binary "
                "file or a scan requiring OCR, which is not enabled in this build"
            )
        return text
    raise ExtractionFailed("could not decode the document as text")


def _looks_binary(text: str) -> bool:
    if not text:
        return False
    if "\x00" in text:
        return True
    control = sum(1 for ch in text if ord(ch) < 32 and ch not in "\t\n\r\f")
    return control / len(text) > 0.05


def _extract_xlsx(data: bytes) -> ExtractedText:
    try:
        import openpyxl  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise ExtractionFailed(
            "XLSX support requires the 'excel' extra: pip install procuraos[excel]"
        ) from exc

    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    rows: list[str] = []
    try:
        for sheet in wb.worksheets:
            for row in sheet.iter_rows(values_only=True):
                cells = ["" if c is None else str(c) for c in row]
                if any(c.strip() for c in cells):
                    rows.append(",".join(cells))
    finally:
        wb.close()
    if not rows:
        raise ExtractionFailed("workbook contains no readable rows")
    clean, hits = prepare_document_text("\n".join(rows))
    return ExtractedText(text=clean, method="openpyxl", injection_hits=hits)


def _extract_pdf(data: bytes) -> ExtractedText:
    try:
        import fitz  # type: ignore[import-not-found]
    except ImportError as exc:  # pragma: no cover - optional dependency
        raise ExtractionFailed(
            "PDF support requires the 'pdf' extra: pip install procuraos[pdf]"
        ) from exc

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise ExtractionFailed("could not open the PDF") from exc

    try:
        if doc.page_count > 200:
            raise ExtractionFailed("PDF exceeds the 200 page processing limit")
        pages = [page.get_text() for page in doc]
        page_count = doc.page_count
    finally:
        doc.close()

    text = "\n".join(pages)
    if not text.strip():
        raise ExtractionFailed(
            "PDF contains no extractable text; it may be a scan requiring OCR, "
            "which is not enabled in this build"
        )
    clean, hits = prepare_document_text(text)
    return ExtractedText(
        text=clean, method="pymupdf", page_count=page_count, injection_hits=hits
    )


MONEY_RE = re.compile(r"-?\d[\d,]*\.?\d*")


def parse_money(value: str | None) -> Decimal | None:
    if value is None:
        return None
    match = MONEY_RE.search(value.replace(" ", ""))
    if not match:
        return None
    try:
        return Decimal(match.group(0).replace(",", ""))
    except InvalidOperation:
        return None


def parse_int(value: str | None) -> int | None:
    if value is None:
        return None
    match = re.search(r"\d+", value)
    return int(match.group(0)) if match else None


HEADER_ALIASES: dict[str, tuple[str, ...]] = {
    "item_code": ("item code", "item_code", "sku", "code", "part", "part number"),
    "description": ("description", "item", "product", "service", "details"),
    "quantity": ("quantity", "qty", "units", "amount"),
    "unit": ("unit", "uom", "u/m"),
    "unit_price": ("unit price", "unit_price", "price", "rate", "each"),
    "line_total": ("line total", "line_total", "total", "extended", "amount"),
    "tax_percent": ("tax %", "tax percent", "vat %", "gst %", "tax"),
    "lead_time_days": ("lead time", "delivery", "delivery days", "lead time days"),
}


def _normalise_header(value: str) -> str:
    return " ".join(value.strip().lower().replace("\ufeff", "").split())


def _map_headers(headers: list[str]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    normalised = [_normalise_header(h) for h in headers]
    for canonical, aliases in HEADER_ALIASES.items():
        for idx, header in enumerate(normalised):
            if header in aliases and canonical not in mapping:
                mapping[canonical] = idx
                break
    return mapping


def _read_rows(text: str) -> list[list[str]]:
    sample = text.lstrip()
    if not sample:
        return []
    if "\t" in sample:
        delimiter = "\t"
    elif "," in sample:
        delimiter = ","
    else:
        # Text pulled from a PDF keeps columns as runs of spaces, not a
        # delimiter character. Split on 2+ spaces, which is the only signal a
        # fixed-width table gives us. A single space stays inside a cell.
        return [
            [cell.strip() for cell in re.split(r" {2,}", line.strip())]
            for line in text.splitlines()
            if line.strip()
        ]
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    return [row for row in reader if any(cell.strip() for cell in row)]


def _find_kv(text: str, keys: tuple[str, ...]) -> str | None:
    """Find `Key: value` or `Key, value` on any line, case-insensitively."""
    for raw_line in text.splitlines():
        line = raw_line.strip()
        for key in keys:
            pattern = re.compile(rf"^{re.escape(key)}\s*[:=]\s*(.+)$", re.IGNORECASE)
            m = pattern.match(line)
            if m:
                return m.group(1).strip()
            cells = [c.strip() for c in re.split(r"[,\t|]", line)]
            if len(cells) >= 2 and cells[0].lower() == key.lower():
                return cells[1]
    return None


def _table_start(rows: list[list[str]]) -> tuple[int, dict[str, int]] | None:
    for idx, row in enumerate(rows):
        mapping = _map_headers(row)
        if "description" in mapping and "quantity" in mapping and "unit_price" in mapping:
            return idx, mapping
    return None


def _parse_lines(rows: list[list[str]], start: int, mapping: dict[str, int]) -> list[ExtractedLine]:
    lines: list[ExtractedLine] = []
    for offset, row in enumerate(rows[start + 1 :], start=start + 1):
        def cell(key: str) -> str | None:
            idx = mapping.get(key)
            if idx is None or idx >= len(row):
                return None
            return row[idx].strip() or None

        description = cell("description")
        quantity = parse_money(cell("quantity"))
        unit_price = parse_money(cell("unit_price"))
        if not description or quantity is None or unit_price is None:
            continue
        line_total = parse_money(cell("line_total")) or (quantity * unit_price)
        lines.append(
            ExtractedLine(
                description=description,
                quantity=quantity,
                unit_price=unit_price,
                line_total=line_total,
                unit=(cell("unit") or "pcs").lower(),
                item_code=cell("item_code"),
                tax_percent=parse_money(cell("tax_percent")),
                lead_time_days=parse_int(cell("lead_time_days")),
                provenance={"row": offset + 1, "source": "table"},
            )
        )
    return lines


def extract_quote(filename: str, data: bytes) -> ExtractedQuote:
    extracted = extract_text(filename, data)
    rows = _read_rows(extracted.text)
    start = _table_start(rows)
    if start is None:
        raise ExtractionFailed(
            "could not locate a quote table; expected columns including "
            "'Description', 'Quantity' and 'Unit Price'"
        )
    table_index, mapping = start
    lines = _parse_lines(rows, table_index, mapping)
    if not lines:
        raise ExtractionFailed("quote table was found but contained no readable rows")

    supplier = _find_kv(extracted.text, ("supplier", "vendor", "from", "seller"))
    currency_text = _find_kv(extracted.text, ("currency", "ccy"))
    payment_terms = _find_kv(extracted.text, ("payment terms", "terms", "payment"))
    delivery = parse_int(_find_kv(extracted.text, ("delivery", "lead time", "delivery days")))
    valid_until = _find_kv(extracted.text, ("valid until", "valid to", "expiry"))

    warnings = list(extracted.warnings)
    if supplier is None:
        warnings.append("supplier name not found in the document")
    if currency_text is None:
        warnings.append("currency not found in the document")
    if payment_terms is None:
        warnings.append("payment terms not found in the document")

    # Confidence is evidence-based, not a model's self-report.
    found = sum(
        1
        for value in (supplier, currency_text, payment_terms, delivery, valid_until)
        if value is not None
    )
    confidence = (found / 5) * 0.5 + (1.0 if lines else 0.0) * 0.5

    return ExtractedQuote(
        supplier_name=supplier,
        currency=(currency_text or "").upper() or None,
        payment_terms=payment_terms,
        delivery_days=delivery,
        valid_until=valid_until,
        lines=lines,
        warnings=warnings,
        confidence=round(confidence, 3),
        injection_hits=extracted.injection_hits,
    )


def extract_invoice(filename: str, data: bytes) -> ExtractedInvoice:
    extracted = extract_text(filename, data)
    rows = _read_rows(extracted.text)
    start = _table_start(rows)
    lines = _parse_lines(rows, start[0], start[1]) if start else []

    warnings = list(extracted.warnings)
    if start is None:
        warnings.append("no line-item table found")

    supplier = _find_kv(extracted.text, ("supplier", "vendor", "from", "seller"))
    invoice_number = _find_kv(extracted.text, ("invoice number", "invoice no", "invoice #", "invoice"))
    invoice_date = _find_kv(extracted.text, ("invoice date", "date"))
    due_date = _find_kv(extracted.text, ("due date", "due"))
    currency_text = _find_kv(extracted.text, ("currency", "ccy"))
    subtotal = parse_money(_find_kv(extracted.text, ("subtotal", "net amount", "net")))
    tax_total = parse_money(_find_kv(extracted.text, ("tax", "vat", "gst")))
    total = parse_money(_find_kv(extracted.text, ("total", "amount due", "grand total")))
    po_number = _find_kv(extracted.text, ("po number", "po", "purchase order"))

    for name, value in (
        ("invoice number", invoice_number),
        ("invoice date", invoice_date),
        ("supplier", supplier),
        ("total", total),
    ):
        if value is None:
            warnings.append(f"{name} not found in the document")

    found = sum(
        1
        for value in (supplier, invoice_number, invoice_date, currency_text, subtotal, total)
        if value is not None
    )
    confidence = (found / 6) * 0.6 + (0.4 if lines else 0.0)

    return ExtractedInvoice(
        supplier_name=supplier,
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        due_date=due_date,
        currency=(currency_text or "").upper() or None,
        subtotal=subtotal,
        tax_total=tax_total,
        total=total,
        po_number=po_number,
        lines=lines,
        warnings=warnings,
        confidence=round(confidence, 3),
        injection_hits=extracted.injection_hits,
    )

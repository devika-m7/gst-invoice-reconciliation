"""Read invoice details from a PDF, then check them with plain rules.

Two readers return the same fields:
- read_with_rules: looks for known labels. Free, but only works on familiar layouts.
- ai_helper.read_with_ai: handles unfamiliar layouts, and needs a Gemini API key.

check_invoice runs after either one, so a wrong reading is caught before it is used.
"""
import re
from datetime import datetime

from pypdf import PdfReader

from reconcile import close, gstin_is_valid

FIELDS = ["supplier", "gstin", "invoice_no", "invoice_date", "taxable_value", "tax", "total"]
GSTIN_PATTERN = r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b"
AMOUNT_PATTERN = r"[:\s]*(?:Rs\.?|INR|₹)?\s*([\d,]+\.\d{2})"


def pdf_text(file):
    """Return the text of a PDF. A scanned photo has no text, so it gives an empty string."""
    return "\n".join(page.extract_text() or "" for page in PdfReader(file).pages).strip()


def find(pattern, text):
    match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
    return match.group(1).strip() if match else None


def to_number(text):
    return float(text.replace(",", "")) if text else None


def to_iso_date(text):
    for style in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d %b %Y"):
        try:
            return datetime.strptime(text or "", style).date().isoformat()
        except ValueError:
            pass
    return None


def read_with_rules(text):
    """Find fields by their labels. Anything not found is returned as None."""
    return {
        "supplier": find(r"^Supplier[:\s]+(.+)$", text),
        "gstin": find(r"^Supplier GSTIN[:\s]+(\S+)$", text),
        "invoice_no": find(r"^Invoice (?:No|Number)\.?[:\s]+(\S+)$", text),
        "invoice_date": to_iso_date(find(r"^(?:Invoice )?Date[:\s]+(.+)$", text)),
        "taxable_value": to_number(find(r"^Taxable Value" + AMOUNT_PATTERN, text)),
        "tax": to_number(find(r"^Total (?:GST|Tax)" + AMOUNT_PATTERN, text)),
        "total": to_number(find(r"^Grand Total" + AMOUNT_PATTERN, text)),
    }


def check_invoice(invoice, text):
    """Return a list of problems. An empty list means that every check passed."""
    problems = [f"{field} not found" for field in FIELDS if invoice.get(field) in (None, "")]
    gstin = invoice.get("gstin")
    if gstin and not gstin_is_valid(gstin):
        problems.append("GSTIN is not valid")
    if invoice.get("invoice_date") and to_iso_date(invoice["invoice_date"]) != invoice["invoice_date"]:
        problems.append("invoice date is not YYYY-MM-DD")

    # Every value must really appear in the PDF. This catches made-up AI values.
    plain = text.upper()
    for field in ("gstin", "invoice_no"):
        value = invoice.get(field)
        if value and str(value).upper() not in plain:
            problems.append(f"{field} does not appear in the PDF")
    printed = {float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*\.\d+|\d[\d,]*", text)}
    for field in ("taxable_value", "tax", "total"):
        value = invoice.get(field)
        # Tax may be printed only as CGST + SGST, so accept a total of two equal halves.
        allowed = value in printed or (
            field == "tax" and value and any(close(value, 2 * n) for n in printed))
        if value is not None and not allowed:
            problems.append(f"{field} does not appear in the PDF")

    amounts = [invoice.get(f) for f in ("taxable_value", "tax", "total")]
    if None not in amounts and not close(amounts[0] + amounts[1], amounts[2]):
        problems.append("taxable value + tax does not equal the total")
    return problems

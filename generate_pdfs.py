"""Create sample invoice PDFs for the invoices that are missing in the sample books.

Layout A uses the labels that read_with_rules knows. Layout B does not, so it needs AI.
The last PDF has a wrong total on purpose, to show that the checks catch it.
"""
from pathlib import Path

import pandas as pd
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from reconcile import NOT_IN_BOOKS

BUYER = "Demo Manufacturing Company (sample buyer)"
FOLDER = Path(__file__).parent / "sample_data"


def layout_a(inv):
    return ["TAX INVOICE (SAMPLE)", "", f"Supplier: {inv['supplier']}", f"Supplier GSTIN: {inv['gstin']}",
            f"Invoice No: {inv['invoice_no']}", f"Invoice Date: {inv['invoice_date']}", "",
            f"Bill To: {BUYER}", "", f"Taxable Value: Rs. {inv['taxable_value']:,.2f}",
            f"Total GST: Rs. {inv['tax']:,.2f}", f"Grand Total: Rs. {inv['total']:,.2f}"]


def layout_b(inv):
    day = pd.to_datetime(inv["invoice_date"]).strftime("%d %b %Y")
    return [inv["supplier"].upper(), f"GST Reg. {inv['gstin']}", "SAMPLE BILL", "",
            f"Ref {inv['invoice_no']} dated {day}", f"Sold to {BUYER}", "",
            f"Goods as per order {inv['taxable_value']:,.2f}",
            f"Add: GST {inv['tax']:,.2f}", f"Amount payable (INR) {inv['total']:,.2f}"]


def save_pdf(path, lines):
    page = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    for i, line in enumerate(lines):
        page.setFont("Helvetica-Bold" if i == 0 else "Helvetica", 16 if i == 0 else 11)
        page.drawString(60, 780 - i * 24, line)
    page.save()


def main():
    gst = pd.read_csv(FOLDER / "gstr2b.csv").set_index("row_id")
    truth = pd.read_csv(FOLDER / "answer_key.csv")
    ids = truth[truth["expected"] == NOT_IN_BOOKS]["gstr2b_id"]
    out = FOLDER / "invoices"
    out.mkdir(exist_ok=True)
    for i, row_id in enumerate(ids):
        inv = gst.loc[row_id].to_dict()
        if i == len(ids) - 1:
            inv["total"] += 500
        layout = layout_a if i % 2 == 0 or i == len(ids) - 1 else layout_b
        name = f"invoice_{i + 1}_layout_{layout.__name__[-1]}.pdf"
        save_pdf(out / name, layout(inv))
        print(name)


if __name__ == "__main__":
    main()

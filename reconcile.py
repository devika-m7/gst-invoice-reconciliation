"""Rule-based matching of a purchase register against a GSTR-2B style file.

No AI is used here: every number comes from plain, testable rules.
"""
import re
from difflib import SequenceMatcher

import pandas as pd

AMOUNT_TOLERANCE = 1.0      # rupees; ignores rounding differences
DATE_WINDOW_DAYS = 5        # used only when invoice numbers are similar, not equal
SIMILARITY_THRESHOLD = 0.75

REQUIRED = ["row_id", "supplier", "gstin", "invoice_no", "invoice_date",
            "taxable_value", "tax", "total"]

MATCHED = "Matched"
AMOUNT = "Amount mismatch"
GSTIN = "GSTIN mismatch"
NUMBER = "Invoice number mismatch"
NOT_IN_2B = "Missing in GSTR-2B"
NOT_IN_BOOKS = "Missing in books"
DUPLICATE = "Duplicate in books"
DUPLICATE_2B = "Duplicate in GSTR-2B"


def normalise_invoice_no(value):
    """'inv/2026/007' and 'INV-2026-7' both become 'INV20267'."""
    parts = re.findall(r"[A-Z]+|\d+", str(value).upper())
    return "".join(str(int(p)) if p.isdigit() else p for p in parts)


def gstin_is_valid(gstin):
    """Check the 15-character GSTIN format and its last (check) character."""
    gstin = str(gstin).upper()
    if not re.fullmatch(r"\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]", gstin):
        return False
    return gstin[-1] == gstin_check_char(gstin[:14])


def gstin_check_char(first14):
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    total = 0
    for i, c in enumerate(first14):
        product = chars.index(c) * (2 if i % 2 else 1)
        total += product // 36 + product % 36
    return chars[(36 - total % 36) % 36]


def prepare(df, name):
    """Check the columns and add a cleaned invoice number."""
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise ValueError(f"{name}: missing columns: {', '.join(missing)}")
    df = df[REQUIRED].copy()
    try:
        df["invoice_date"] = pd.to_datetime(df["invoice_date"], format="%Y-%m-%d")
        for col in ["taxable_value", "tax", "total"]:
            df[col] = pd.to_numeric(df[col])
    except (ValueError, TypeError) as err:
        raise ValueError(f"{name}: dates must be YYYY-MM-DD and amounts must be numbers") from err
    if df[REQUIRED].isna().any().any():
        raise ValueError(f"{name}: some required cells are empty")
    df["gstin"] = df["gstin"].astype(str).str.strip().str.upper()
    df["key"] = df["invoice_no"].map(normalise_invoice_no)
    return df


def close(a, b):
    return abs(a - b) <= AMOUNT_TOLERANCE


def make_row(status, reason, book=None, gst=None):
    main = book if book is not None else gst
    book_tax = float(book["tax"]) if book is not None else 0.0
    gst_tax = float(gst["tax"]) if gst is not None else 0.0
    if status in (MATCHED, NOT_IN_BOOKS, DUPLICATE_2B):
        to_review = 0.0
    elif status == AMOUNT:
        to_review = max(0.0, book_tax - gst_tax)
    else:
        to_review = book_tax
    return {
        "status": status,
        "supplier": main["supplier"],
        "invoice_no": main["invoice_no"],
        "invoice_date": main["invoice_date"].date(),
        "books_gstin": book["gstin"] if book is not None else "",
        "gstr2b_gstin": gst["gstin"] if gst is not None else "",
        "books_tax": book_tax,
        "gstr2b_tax": gst_tax,
        "tax_to_review": round(to_review, 2),
        "reason": reason,
        "books_id": book["row_id"] if book is not None else "",
        "gstr2b_id": gst["row_id"] if gst is not None else "",
    }


def reconcile(books, gstr2b):
    """Return one row per invoice, with a status and a plain-English reason."""
    books = prepare(books, "Purchase register")
    gstr2b = prepare(gstr2b, "GSTR-2B file")
    results = []

    # Step 1: set aside repeated entries, keeping the first one.
    repeated = books.duplicated(["gstin", "key"])
    for _, b in books[repeated].iterrows():
        results.append(make_row(DUPLICATE, "Same supplier and invoice number entered again in books", b))
    repeated_2b = gstr2b.duplicated(["gstin", "key"])
    for _, g in gstr2b[repeated_2b].iterrows():
        results.append(make_row(DUPLICATE_2B, "Same invoice appears again in GSTR-2B", gst=g))

    open_gst = {(g["gstin"], g["key"]): g for _, g in gstr2b[~repeated_2b].iterrows()}
    open_books = []

    # Step 2: match on GSTIN + cleaned invoice number, then compare amounts.
    for _, b in books[~repeated].iterrows():
        g = open_gst.pop((b["gstin"], b["key"]), None)
        if g is None:
            open_books.append(b)
        elif close(b["tax"], g["tax"]) and close(b["taxable_value"], g["taxable_value"]):
            results.append(make_row(MATCHED, "GSTIN, invoice number and amounts agree", b, g))
        else:
            reason = (f"Books: taxable {b['taxable_value']:.2f}, tax {b['tax']:.2f}. "
                      f"GSTR-2B: taxable {g['taxable_value']:.2f}, tax {g['tax']:.2f}")
            results.append(make_row(AMOUNT, reason, b, g))

    # Step 3: same invoice number and total, but a different GSTIN.
    still_open = []
    for b in open_books:
        hit = next((k for k, g in open_gst.items()
                    if g["key"] == b["key"] and close(g["total"], b["total"])), None)
        if hit is None:
            still_open.append(b)
            continue
        g = open_gst.pop(hit)
        note = "" if gstin_is_valid(b["gstin"]) else " (GSTIN in books fails the check-digit test)"
        results.append(make_row(GSTIN, f"Books {b['gstin']} vs GSTR-2B {g['gstin']}{note}", b, g))

    # Step 4: same supplier and total, close date, and a similar invoice number.
    for b in still_open:
        best, best_score = None, SIMILARITY_THRESHOLD
        for k, g in open_gst.items():
            if g["gstin"] != b["gstin"] or not close(g["total"], b["total"]):
                continue
            if abs((g["invoice_date"] - b["invoice_date"]).days) > DATE_WINDOW_DAYS:
                continue
            score = SequenceMatcher(None, b["key"], g["key"]).ratio()
            if score >= best_score:
                best, best_score = k, score
        if best is None:
            results.append(make_row(NOT_IN_2B, "In books, but not found in GSTR-2B", b))
        else:
            g = open_gst.pop(best)
            results.append(make_row(NUMBER, f"Books {b['invoice_no']} vs GSTR-2B {g['invoice_no']}", b, g))

    # Step 5: whatever is left in GSTR-2B was never entered in books.
    for g in open_gst.values():
        results.append(make_row(NOT_IN_BOOKS, "In GSTR-2B, but not entered in books", gst=g))

    return pd.DataFrame(results)


def draft_email(row):
    """Template email for issues that the supplier can fix. Always review before sending."""
    asks = {
        NOT_IN_2B: "This invoice is in our books but not in our GSTR-2B. Please confirm whether it was reported in your GSTR-1.",
        AMOUNT: f"The amounts do not agree. {row['reason']}. Please confirm the correct figures.",
        GSTIN: f"The GSTIN does not agree. {row['reason']}. Please confirm the correct GSTIN.",
        NUMBER: f"The invoice number does not agree. {row['reason']}. Please confirm the correct number.",
    }
    if row["status"] not in asks:
        return None
    return (f"Subject: Query on invoice {row['invoice_no']}\n\n"
            f"Dear {row['supplier']} team,\n\n"
            f"We are reconciling invoice {row['invoice_no']} dated {row['invoice_date']}. "
            f"{asks[row['status']]}\n\nThank you.")

import pandas as pd
import pytest

import reconcile as rc
from generate_data import fake_gstin, generate
import random

G1, G2 = (fake_gstin(random.Random(n)) for n in (1, 2))


def frame(*rows):
    base = {"row_id": "1", "supplier": "Asha", "gstin": G1, "invoice_no": "AS/001",
            "invoice_date": "2026-11-05", "taxable_value": 1000, "tax": 180, "total": 1180}
    return pd.DataFrame([{**base, **r} for r in rows], columns=rc.REQUIRED)


def status(books, gst):
    return sorted(rc.reconcile(books, gst)["status"])


def test_format_and_rounding_are_not_flagged():
    assert status(frame({"invoice_no": "as-1", "tax": 180.4}), frame({})) == [rc.MATCHED]


def test_each_error_type():
    assert status(frame({"tax": 200, "total": 1200}), frame({})) == [rc.AMOUNT]
    assert status(frame({"gstin": G2}), frame({})) == [rc.GSTIN]
    assert status(frame({"invoice_no": "AS/1234"}), frame({"invoice_no": "AS/1243"})) == [rc.NUMBER]
    assert status(frame({}, {"row_id": "2"}), frame({})) == [rc.DUPLICATE, rc.MATCHED]


def test_missing_on_either_side():
    empty = frame({}).iloc[0:0]
    assert status(frame({}), empty) == [rc.NOT_IN_2B]
    assert status(empty, frame({})) == [rc.NOT_IN_BOOKS]


def test_monthly_bills_with_same_amount_are_not_merged():
    books = frame({"invoice_no": "RENT/101", "invoice_date": "2026-10-01"})
    gst = frame({"invoice_no": "RENT/102", "invoice_date": "2026-11-01"})
    assert status(books, gst) == [rc.NOT_IN_2B, rc.NOT_IN_BOOKS]


def test_gstin_check_digit():
    assert rc.gstin_is_valid("27AAPFU0939F1ZV")
    assert not rc.gstin_is_valid("27AAPFU0939F1ZA")


def test_bad_file_gives_clear_error():
    with pytest.raises(ValueError, match="missing columns"):
        rc.reconcile(frame({}).drop(columns="tax"), frame({}))


def test_every_input_row_appears_once():
    books, gst, _ = generate(7)
    out = rc.reconcile(books, gst)
    assert sorted(i for i in out["books_id"] if i) == sorted(books["row_id"])
    assert sorted(i for i in out["gstr2b_id"] if i) == sorted(gst["row_id"])

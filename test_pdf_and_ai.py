"""These tests use a fake AI client, so they need no API key or internet."""
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import ai_helper as ai
from pdf_reader import check_invoice, pdf_text, read_with_rules
from reconcile import MATCHED, reconcile

DATA = Path(__file__).parent / "sample_data"
PDFS = sorted((DATA / "invoices").glob("*.pdf"))
GOOD_A = [p for p in PDFS[:-1] if "layout_a" in p.name]


def fake_client(answer):
    def generate_content(**kwargs):
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(text=answer)
    return SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))


def sample_issues():
    result = reconcile(pd.read_csv(DATA / "purchase_register.csv"), pd.read_csv(DATA / "gstr2b.csv"))
    return result[result["status"] != MATCHED]


@pytest.mark.parametrize("path", GOOD_A, ids=lambda p: p.name)
def test_rules_read_known_layout(path):
    text = pdf_text(path)
    invoice = read_with_rules(text)
    assert check_invoice(invoice, text) == []
    row = pd.read_csv(DATA / "gstr2b.csv").set_index("invoice_no").loc[invoice["invoice_no"]]
    assert (invoice["gstin"], invoice["total"]) == (row["gstin"], row["total"])


def test_wrong_total_is_caught():
    text = pdf_text(PDFS[-1])
    assert check_invoice(read_with_rules(text), text) == ["taxable value + tax does not equal the total"]


def test_unknown_layout_is_reported_not_guessed():
    text = pdf_text(next(p for p in PDFS if "layout_b" in p.name))
    assert "gstin not found" in check_invoice(read_with_rules(text), text)


def test_made_up_ai_value_is_caught():
    text = pdf_text(GOOD_A[0])
    wrong = dict(read_with_rules(text), invoice_no="FAKE/999")
    invoice = ai.read_with_ai(text, "key", fake_client(json.dumps(wrong)))
    assert check_invoice(invoice, text) == ["invoice_no does not appear in the PDF"]


def test_bad_ai_answers_give_clear_errors():
    for answer in ("not json", "", RuntimeError("no internet")):
        with pytest.raises(ai.AIError):
            ai.read_with_ai("text", "key", fake_client(answer))


def test_summary_with_invented_figure_is_rejected():
    issues = sample_issues()
    good = f"There are {len(issues)} issues. Check invoices missing in GSTR-2B first."
    assert ai.write_summary(issues, "key", fake_client(good)) == good
    with pytest.raises(ai.AIError, match="rejected"):
        ai.write_summary(issues, "key", fake_client("You will save ₹9,87,654."))

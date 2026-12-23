"""Create synthetic invoices with known, planted errors. No real company data is used."""
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

import reconcile as rc

SUPPLIERS = ["Asha Packaging", "Bharat Fasteners", "Chitra Chemicals", "Deepak Transport",
             "Eastern Paper", "Falcon Tools", "Ganga Textiles", "Himalaya Electricals"]
COLUMNS = rc.REQUIRED


def fake_gstin(rng):
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    first14 = (rng.choice(["09", "07", "29", "27"]) + "".join(rng.choices(letters, k=5))
               + f"{rng.randint(0, 9999):04d}" + rng.choice(letters) + "1Z")
    return first14 + rc.gstin_check_char(first14)


def swap_digits(text):
    """Typing mistake: swap the last two different neighbouring digits."""
    chars = list(text)
    for i in range(len(chars) - 1, 0, -1):
        if chars[i].isdigit() and chars[i - 1].isdigit() and chars[i] != chars[i - 1]:
            chars[i], chars[i - 1] = chars[i - 1], chars[i]
            return "".join(chars)
    return text


def set_amounts(row, taxable, rate):
    row["taxable_value"] = round(taxable, 2)
    row["tax"] = round(taxable * rate, 2)
    row["total"] = round(row["taxable_value"] + row["tax"], 2)


def generate(seed=42):
    rng = random.Random(seed)
    gstins = {s: fake_gstin(rng) for s in SUPPLIERS}
    plan = ([rc.MATCHED] * 150 + [rc.AMOUNT] * 12 + [rc.GSTIN] * 8 + [rc.NUMBER] * 8
            + [rc.NOT_IN_2B] * 10 + [rc.NOT_IN_BOOKS] * 6 + [rc.DUPLICATE] * 6
            + ["hard"] * 4)
    rng.shuffle(plan)
    books, gstr2b, truth = [], [], []

    def add(target, prefix, row):
        row = dict(row, row_id=f"{prefix}{len(target) + 1:04d}")
        target.append(row)
        return row["row_id"]

    for i, case in enumerate(plan):
        supplier = rng.choice(SUPPLIERS)
        rate = rng.choice([0.05, 0.18])
        base = {"supplier": supplier, "gstin": gstins[supplier],
                "invoice_no": f"{supplier[:2].upper()}/2026/{i + 101:04d}",
                "invoice_date": (date(2026, 11, 1) + timedelta(days=rng.randint(0, 29))).isoformat()}
        set_amounts(base, rng.uniform(2000, 90000), rate)
        b, g = dict(base), dict(base)

        # Harmless differences that must NOT be flagged.
        if rng.random() < 0.4:
            b["invoice_no"] = b["invoice_no"].replace("/", "-").lower()
        if rng.random() < 0.3:
            b["tax"] = float(round(b["tax"]))
            b["total"] = round(b["taxable_value"] + b["tax"], 2)

        if case == rc.AMOUNT:
            set_amounts(b, base["taxable_value"] * rng.choice([1.1, 0.9, 1.01]), rate)
        if case in (rc.GSTIN, "hard"):
            b["gstin"] = swap_digits(b["gstin"])
        if case == rc.NUMBER:
            b["invoice_no"] = swap_digits(b["invoice_no"])
        if case == "hard":      # two errors in one invoice
            set_amounts(b, base["taxable_value"] * 1.1, rate)

        expected = rc.GSTIN if case == "hard" else case
        b_id = g_id = ""
        if case != rc.NOT_IN_BOOKS:
            b_id = add(books, "B", b)
        if case != rc.NOT_IN_2B:
            g_id = add(gstr2b, "G", g)
        if case == rc.DUPLICATE:
            truth.append({"books_id": b_id, "gstr2b_id": g_id, "expected": rc.MATCHED, "hard": False})
            b_id, g_id = add(books, "B", b), ""
        truth.append({"books_id": b_id, "gstr2b_id": g_id, "expected": expected, "hard": case == "hard"})

    return (pd.DataFrame(books)[COLUMNS], pd.DataFrame(gstr2b)[COLUMNS], pd.DataFrame(truth))


if __name__ == "__main__":
    folder = Path(__file__).parent / "sample_data"
    folder.mkdir(exist_ok=True)
    for name, frame in zip(["purchase_register", "gstr2b", "answer_key"], generate()):
        frame.to_csv(folder / f"{name}.csv", index=False)
        print(f"{name}.csv: {len(frame)} rows")

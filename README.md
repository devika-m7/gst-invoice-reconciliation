# GST Invoice Reconciliation

A Streamlit app that reads supplier invoices, compares a company's purchase register with a GSTR-2B style file, finds invoices that do not agree, and explains why.

All sample data is synthetic.

![Reconcile tab](screenshot.png)

![PDF tab](screenshot_pdf.png)

## Why it matters

A business claims GST credit on its purchases. If an invoice in its books does not agree with what the supplier reported, that credit may be delayed or questioned. Checking this by hand in Excel is slow.

## What it finds

| Status | Meaning |
|---|---|
| Amount mismatch | Taxable value or tax differs by more than ₹1 |
| GSTIN mismatch | Same invoice number and total, different supplier GSTIN |
| Invoice number mismatch | Same supplier and total, close date, similar invoice number |
| Missing in GSTR-2B | Entered in books, not reported by the supplier |
| Missing in books | Reported by the supplier, not entered in books |
| Duplicate | Same supplier and invoice number entered twice |

It ignores harmless differences, such as `AS/2026/0101` vs `as-2026-101` and small rounding.

A person then marks each issue as "Confirm issue" or "Ignore" and downloads an Excel report. The app also drafts an email to the supplier from a template. It never sends anything.

## How it works

1. Clean the invoice numbers.
2. Set aside duplicates.
3. Match on GSTIN + invoice number, then compare amounts.
4. For the rest, look for a wrong GSTIN, then a mistyped invoice number.
5. Report whatever is still unmatched.

All matching uses plain Python rules, so every result can be traced and tested.

## Where AI is used

| Job | Done by |
|---|---|
| Matching, amounts and totals | Python rules only |
| Reading a PDF with a known layout | Python rules |
| Reading a PDF with an unfamiliar layout | Gemini |
| Short summary for a finance manager | Gemini, using totals calculated in Python |

AI output is checked before it is used:

- The GSTIN must pass the check-digit test.
- The GSTIN, invoice number and amounts must appear in the PDF text.
- Taxable value + tax must equal the total.
- A summary with a figure that is not in the results is rejected.

An invoice that fails a check cannot be added to the books.

**API key:** AI is optional. Get a key from Google AI Studio and type it in the sidebar. It is not saved. Do not send real company invoices on the free tier, because Google may use that data.

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py
```

Other commands:

```bash
python generate_data.py   # recreate the sample CSV files
python generate_pdfs.py   # recreate the sample invoice PDFs
python -m pytest          # run the tests
python evaluate.py        # measure accuracy on planted errors
```

To use your own files, copy the column names in `sample_data/purchase_register.csv`. Dates must be `YYYY-MM-DD`.

## Results

`evaluate.py` creates 20 random datasets with planted errors:

| Measure | Result |
|---|---|
| Planted errors flagged | 1080 of 1080 |
| Flagged with the right reason | 977 of 1080 (90.5%) |
| Clean invoices wrongly flagged | 7 of 3120 |

These numbers are for synthetic data with error types I chose. Real data will be messier.

The reading of PDFs by AI has not been measured yet. The automatic tests use a fake AI client.

## Files

| File | Purpose |
|---|---|
| `reconcile.py` | Matching rules |
| `pdf_reader.py` | Reads PDFs and checks the values |
| `ai_helper.py` | Gemini calls and checks |
| `app.py` | Streamlit screen |
| `generate_data.py`, `generate_pdfs.py` | Create sample data |
| `evaluate.py` | Measures accuracy |
| `test_*.py` | Automatic tests |

## Known limits

- **Two errors in one invoice** (wrong GSTIN and wrong amount) are shown as "missing" instead of "GSTIN mismatch".
- **A mistyped number that equals another real invoice number** from the same supplier can be shown as a duplicate or an amount mismatch.
- Scanned invoices (photos) are not supported, because they contain no text.
- It reads a simplified CSV, not the official GSTR-2B file.
- It does not decide whether credit is legally allowed. It is not tax advice.

## Next steps

- [ ] Measure AI reading accuracy on more invoice layouts
- [ ] Support scanned invoices
- [ ] Support the official GSTR-2B format
- [ ] Deploy on Streamlit Community Cloud

"""Streamlit screen: read invoice PDFs, reconcile, review each issue, export to Excel."""
from io import BytesIO
from pathlib import Path

import pandas as pd
import streamlit as st

from ai_helper import AIError, read_with_ai, write_summary
from pdf_reader import FIELDS, check_invoice, pdf_text, read_with_rules
from reconcile import MATCHED, draft_email, normalise_invoice_no, reconcile

SAMPLE = Path(__file__).parent / "sample_data"

st.set_page_config(page_title="GST Invoice Reconciliation", layout="wide")
st.title("GST Invoice Reconciliation")
st.caption("Compares a purchase register with a GSTR-2B style file. The sample data is synthetic.")

added = st.session_state.setdefault("added", [])       # invoices added from PDFs
read = st.session_state.setdefault("read", [])         # latest PDF results

with st.sidebar:
    st.header("AI (optional)")
    api_key = st.text_input("Gemini API key", type="password", help="Used for this session only. Never saved.")
    st.caption("Without a key, the app reads only known PDF layouts. "
               "Don't use real company invoices on Gemini's free tier: Google may use that data.")
    st.header("Your data")
    books_file = st.file_uploader("Purchase register (CSV)", type="csv")
    gst_file = st.file_uploader("GSTR-2B style file (CSV)", type="csv")

if bool(books_file) != bool(gst_file):
    st.info("Upload both CSV files to use your own data.")
    st.stop()
if not books_file:
    st.info("Showing sample data. Upload both CSV files in the sidebar to use your own.")

reconcile_tab, pdf_tab = st.tabs(["Reconcile", "Add invoices from PDF"])


def read_pdf(name, file):
    """Try the free rules first. Use AI only if they fail and a key is given."""
    try:
        text = pdf_text(file)
    except Exception:
        return {"file": name, "read_by": "-", "problems": "This PDF could not be opened"}
    if not text:
        return {"file": name, "read_by": "-", "problems": "No text found (scanned image)"}
    invoice, read_by = read_with_rules(text), "Rules"
    problems = check_invoice(invoice, text)
    if any("not found" in p for p in problems) and api_key:
        try:
            invoice, read_by = read_with_ai(text, api_key), "AI"
            problems = check_invoice(invoice, text)
        except AIError as err:
            problems = [str(err)]
    return {"file": name, "read_by": read_by, "problems": "; ".join(problems), **invoice}


with pdf_tab:
    st.write("Read supplier invoices and add them to the purchase register. "
             "Only invoices that pass every check can be added.")
    pdfs = st.file_uploader("Invoice PDFs", type="pdf", accept_multiple_files=True)
    one, two = st.columns(2)
    if one.button("Read uploaded PDFs", disabled=not pdfs, width="stretch"):
        read[:] = [read_pdf(f.name, f) for f in pdfs]
    if two.button("Read the sample PDFs", width="stretch"):
        read[:] = [read_pdf(p.name, p) for p in sorted((SAMPLE / "invoices").glob("*.pdf"))]

    if read:
        table = pd.DataFrame(read).reindex(columns=["file", "read_by", "problems", *FIELDS])
        table.insert(1, "check", table["problems"].map(lambda p: "Needs attention" if p else "Passed"))
        st.dataframe(table, hide_index=True)
        done = {(r["gstin"], normalise_invoice_no(r["invoice_no"])) for r in added}
        ready = [r for r in read if not r["problems"]
                 and (r["gstin"], normalise_invoice_no(r["invoice_no"])) not in done]
        if st.button(f"Add {len(ready)} checked invoices to books", disabled=not ready, type="primary"):
            for r in ready:
                added.append({"row_id": f"PDF{len(added) + 1:03d}", **{f: r[f] for f in FIELDS}})
            st.rerun()
    if added:
        st.success(f"{len(added)} invoices added from PDFs. Open the Reconcile tab to see the effect.")
        if st.button("Remove added invoices"):
            added.clear()
            st.rerun()

with reconcile_tab:
    try:
        books = pd.read_csv(books_file or SAMPLE / "purchase_register.csv")
        gstr2b = pd.read_csv(gst_file or SAMPLE / "gstr2b.csv")
        if added:
            books = pd.concat([books, pd.DataFrame(added)], ignore_index=True)
        result = reconcile(books, gstr2b)
    except ValueError as err:
        st.error(str(err))
        st.stop()
    if result.empty:
        st.info("Both files are empty.")
        st.stop()

    issues = result[result["status"] != MATCHED].reset_index(drop=True)
    a, b, c = st.columns(3)
    a.metric("Matched invoices", int((result["status"] == MATCHED).sum()))
    b.metric("Issues to review", len(issues))
    c.metric("Tax amount to review", f"₹{issues['tax_to_review'].sum():,.0f}")
    if issues.empty:
        st.success("No issues found.")
        st.stop()

    st.subheader("Issues by type")
    st.bar_chart(issues["status"].value_counts(), horizontal=True)

    if st.button("Write AI summary", disabled=not api_key, help="Needs a Gemini API key"):
        try:
            st.info(write_summary(issues, api_key))
        except AIError as err:
            st.warning(str(err))

    st.subheader("Review")
    issues.insert(0, "decision", "Pending")
    reviewed = st.data_editor(
        issues,
        hide_index=True,
        disabled=[col for col in issues.columns if col != "decision"],
        column_config={"decision": st.column_config.SelectboxColumn(
            "Decision", options=["Pending", "Confirm issue", "Ignore"], required=True)},
    )

    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        reviewed.to_excel(writer, sheet_name="Issues", index=False)
        result[result["status"] == MATCHED].to_excel(writer, sheet_name="Matched", index=False)
    st.download_button("Download Excel report", buffer.getvalue(), "reconciliation_report.xlsx")

    emails = {f"{r['invoice_no']} | {r['supplier']} | {r['status']}": draft_email(r)
              for _, r in reviewed.iterrows() if draft_email(r)}
    if emails:
        st.subheader("Draft supplier email")
        choice = st.selectbox("Invoice", list(emails))
        st.code(emails[choice], language=None, wrap_lines=True)

"""Read-only Streamlit view of collected annual financials."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from us_invest import financial_store, store
from us_invest.financial_data import FinancialError, assess_health, free_cash_flow, load_universe


def show_financial_health(database_url: str) -> None:
    st.subheader("US financial health")
    st.caption("Reported annual financials. Health checks are screening rules, not investment recommendations.")
    try:
        companies = load_universe()
        by_symbol = {company.symbol: company for company in companies}
        symbol = st.selectbox("Company", list(by_symbol),
                              format_func=lambda s: f"{s} — {by_symbol[s].name}",
                              key="financial_health_company")
        company = by_symbol[symbol]
        conn = store.connect(database_url)
        try:
            rows = financial_store.read_company(conn, company.cik)
        finally:
            conn.close()
    except (FinancialError, store.StoreError) as exc:
        st.error(str(exc))
        return
    if not rows:
        st.info("Financial health: Unknown. No annual financials are stored for this company. "
                "Run its batch manually in GitHub Actions to check for available filings.")
        return

    health = assess_health(rows, company.sector, company.industry)
    st.metric("Financial health", health.status)
    if health.status == "Separate review":
        st.info(health.reasons[0])
    elif health.checks:
        for check in health.checks:
            st.write(check)
        for reason in health.reasons:
            st.write(reason)
    elif health.status == "Unknown" and company.sector.casefold() == "financials":
        for reason in health.reasons:
            st.write(reason)
    else:
        st.write(f"Profitable years: {health.profitable_years}/5")
        st.write(f"Positive operating cash flow years: {health.positive_ocf_years}/5")
        st.write(f"Positive free cash flow years: {health.positive_fcf_years}/5")
        for reason in health.reasons:
            st.write(reason)
    st.caption("Latest stored fiscal year: " + str(rows[0]["fiscal_end"]))
    display = [{
        "Fiscal year end": row["fiscal_end"],
        "Revenue ($)": row["revenue"],
        "Net income ($)": row["net_income"],
        "Operating cash flow ($)": row["operating_cash_flow"],
        "Capex ($)": row["capex"],
        "Free cash flow ($)": free_cash_flow(row),
    } for row in rows]
    if company.sector.casefold() == "financials":
        for item, row in zip(display, rows):
            for name, label in (("assets", "Assets ($)"), ("equity", "Book equity ($)"),
                                ("claims_incurred", "Claims incurred ($)"),
                                ("premiums_earned", "Earned premiums ($)")):
                item[label] = (row.get("sector_metrics") or {}).get(name, {}).get("value")
    frame = pd.DataFrame(display)
    for column in frame.columns[1:]:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    st.dataframe(frame, hide_index=True)

    filings = {}
    for row in rows:
        for fact in [*(row["provenance"] or {}).values(), *(row.get("sector_metrics") or {}).values()]:
            accession = fact.get("accession", "")
            if accession:
                filings[accession] = fact.get("filed", "")
    if filings:
        with st.expander("SEC filing sources"):
            for accession, filed in sorted(filings.items(), key=lambda item: item[1], reverse=True):
                url = f"https://www.sec.gov/Archives/edgar/data/{int(company.cik)}/{accession.replace('-', '')}/"
                st.link_button(f"{accession} · filed {filed}", url)

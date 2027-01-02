"""Read-only Streamlit view of collected annual financials."""
from __future__ import annotations

import pandas as pd
import streamlit as st
from datetime import datetime, timezone

from us_invest import financial_store, store, valuation_store
from us_invest.financial_data import FinancialError, assess_health, free_cash_flow, load_universe
from us_invest.financial_screen import screen_companies
from us_invest.valuation import valuation_screen


def show_financial_health(database_url: str) -> None:
    st.subheader("US financial health")
    st.caption("Reported annual financials. Health checks are screening rules, not investment recommendations.")
    view = st.radio("View", ["Passing stocks", "Valuation", "Company details"], horizontal=True,
                    key="financial_health_view")
    if view == "Passing stocks":
        _show_passing_stocks(database_url)
    elif view == "Valuation":
        _show_valuation(database_url)
    else:
        _show_company_details(database_url)


def _show_valuation(database_url: str) -> None:
    as_of = datetime.now(timezone.utc).date()
    try:
        companies = load_universe()
        conn = store.connect(database_url)
        try:
            rows = financial_store.read_screen_rows(conn, [c.cik for c in companies])
            snapshots = valuation_store.read_snapshots(conn, [c.symbol for c in companies])
        finally:
            conn.close()
        passing, _ = screen_companies(companies, rows)
        results = valuation_screen(companies, {r["Symbol"] for r in passing}, snapshots, as_of)
    except (FinancialError, store.StoreError) as exc:
        st.error(str(exc))
        return
    st.caption("Trailing P/E drives the valuation label. Forward P/E is a supporting comparison. "
               "Both come from Yahoo Finance snapshots. Comparisons use fresh positive P/E "
               "within 14 days, with at least five issuers per peer group. This is a relative "
               "screen, not a buy or sell signal.")
    if not results:
        st.info("No stocks pass the financial health rules yet.")
        return
    frame = pd.DataFrame(results)
    st.metric("Passing stocks with a peer comparison", int((frame["Valuation"].isin(
        ["Below peer median", "Near peer median", "Above peer median"]
    )).sum()))
    st.caption("Industry peers are preferred, with sector fallback. The median includes "
               "all available issuers in the snapshot. Each P/E has its own peer group and "
               "fresh positive count, out of the full group size.")
    labels = st.multiselect("Valuation", ["Below peer median", "Near peer median", "Above peer median",
                                         "Not meaningful", "Unknown"], key="valuation_labels")
    sectors = st.multiselect("Sector", sorted(frame["Sector"].unique()), key="valuation_sectors")
    if labels:
        frame = frame[frame["Valuation"].isin(labels)]
    if sectors:
        frame = frame[frame["Sector"].isin(sectors)]
    st.dataframe(frame, hide_index=True)
    st.caption("Below/above means trailing P/E is at least 20% below/above its peer median. "
               "Forward earnings estimates can be wrong. Unknown includes missing or stale data.")


def _show_passing_stocks(database_url: str) -> None:
    try:
        companies = load_universe()
        conn = store.connect(database_url)
        try:
            rows = financial_store.read_screen_rows(conn, [company.cik for company in companies])
        finally:
            conn.close()
        passing, counts = screen_companies(companies, rows)
    except (FinancialError, store.StoreError) as exc:
        st.error(str(exc))
        return

    st.metric("Passing stocks", counts.get("Pass", 0))
    st.caption(
        f"Snapshot securities: {len(companies)} · Review: {counts.get('Review', 0)} · "
        f"Unknown: {counts.get('Unknown', 0)} · Separate review: {counts.get('Separate review', 0)}. "
        "Counts include share classes. Results use the latest stored annual filings."
    )
    if not passing:
        st.info("No stored companies currently pass. Collect the relevant batches in GitHub Actions "
                "and check the Unknown or Separate review results in Company details.")
        return
    frame = pd.DataFrame(passing)
    sectors = st.multiselect("Sector", sorted(frame["Sector"].unique()), key="financial_screen_sectors")
    query = st.text_input("Search symbol or company", key="financial_screen_query").strip()
    if sectors:
        frame = frame[frame["Sector"].isin(sectors)]
    if query:
        mask = (frame["Symbol"].str.contains(query, case=False, regex=False)
                | frame["Company"].str.contains(query, case=False, regex=False))
        frame = frame[mask]
    st.caption(f"{len(frame)} of {len(passing)} passing securities. Select a column header to sort.")
    st.dataframe(frame, hide_index=True)


def _show_company_details(database_url: str) -> None:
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

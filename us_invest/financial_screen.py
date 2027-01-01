"""Build an explainable shortlist from stored annual financials."""
from __future__ import annotations

from collections import Counter
from typing import Mapping, Sequence

from us_invest.financial_data import Company, assess_health


def screen_companies(companies: Sequence[Company], rows_by_cik: Mapping[str, Sequence[dict]]) -> tuple[list[dict], dict[str, int]]:
    """Return only passing securities and counts for the whole snapshot."""
    passing = []
    counts = Counter()
    for company in companies:
        rows = rows_by_cik.get(company.cik, [])
        if not rows:
            counts["Unknown"] += 1
            continue
        health = assess_health(rows, company.sector, company.industry)
        counts[health.status] += 1
        if health.status != "Pass":
            continue
        checks = health.checks or (
            f"Positive income {health.profitable_years}/5",
            f"Positive operating cash flow {health.positive_ocf_years}/5",
            f"Positive free cash flow {health.positive_fcf_years}/5",
        )
        passing.append({
            "Symbol": company.symbol, "Company": company.name, "Sector": company.sector,
            "Industry": company.industry, "Latest fiscal year": max(r["fiscal_end"] for r in rows),
            "Checks": " · ".join(checks),
        })
    return passing, dict(counts)

"""Forward P/E screening using observed, dated snapshots."""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from statistics import median
from typing import Mapping, Sequence

from us_invest.financial_data import Company

FRESH_DAYS = 14
MIN_PEERS = 5


def finite_pe(value) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except (InvalidOperation, ValueError):
        return None


def valuation_screen(
    companies: Sequence[Company], passing: set[str], snapshots: Mapping[str, dict], as_of: date
) -> list[dict]:
    """Compare fresh positive multiples with industry peers, then sector peers."""
    latest, observed = {}, {}
    for company in companies:
        row = snapshots.get(company.symbol)
        if not row:
            continue
        day, value = row["observed_on"], finite_pe(row.get("forward_pe"))
        if day > as_of:
            continue
        observed[company.symbol] = (day, value)
        if (as_of - day).days <= FRESH_DAYS and value is not None and value > 0:
            latest[company.symbol] = (day, value)

    industries, sectors = defaultdict(dict), defaultdict(dict)
    industry_sizes, sector_sizes = defaultdict(set), defaultdict(set)
    for company in companies:
        industry_key = (company.sector, company.industry)
        industry_sizes[industry_key].add(company.cik)
        sector_sizes[company.sector].add(company.cik)
        if company.symbol in latest:
            value = latest[company.symbol][1]
            industries[industry_key].setdefault(company.cik, value)
            sectors[company.sector].setdefault(company.cik, value)

    result = []
    for company in companies:
        if company.symbol not in passing:
            continue
        item = {"Symbol": company.symbol, "Company": company.name, "Sector": company.sector,
                "Industry": company.industry, "Observed on": None, "Forward P/E": None,
                "Peer group": None, "Peer count": None, "Peer group size": None, "Peer median P/E": None,
                "Vs peer median (%)": None, "Valuation": "Unknown"}
        if company.symbol in observed:
            day, value = observed[company.symbol]
            item["Observed on"] = day
            if (as_of - day).days <= FRESH_DAYS and value is not None and value <= 0:
                item["Valuation"] = "Not meaningful"
        if company.symbol not in latest:
            result.append(item)
            continue
        day, pe = latest[company.symbol]
        industry_key = (company.sector, company.industry)
        peers = industries[industry_key] if company.industry else {}
        group = "Industry"
        group_size = len(industry_sizes[industry_key])
        if len(peers) < MIN_PEERS:
            peers, group = sectors[company.sector], "Sector"
            group_size = len(sector_sizes[company.sector])
        item.update({"Observed on": day, "Forward P/E": float(pe),
                     "Peer group": group, "Peer count": len(peers), "Peer group size": group_size})
        if len(peers) >= MIN_PEERS:
            middle = median(peers.values())
            difference = (pe / middle - 1) * 100
            label = ("Below peer median" if difference <= -20 else
                     "Above peer median" if difference >= 20 else "Near peer median")
            item.update({"Peer group": group, "Peer count": len(peers), "Peer median P/E": float(middle),
                         "Vs peer median (%)": float(difference), "Valuation": label})
        result.append(item)
    return result

"""Relative valuation screening using dated P/E observations."""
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


def _compare(companies, snapshots, as_of, value_key, date_key):
    latest, observed = {}, {}
    for company in companies:
        row = snapshots.get(company.symbol)
        if not row:
            continue
        day, value = row.get(date_key), finite_pe(row.get(value_key))
        if day is None or day > as_of:
            continue
        observed[company.symbol] = (day, value)
        if (as_of - day).days <= FRESH_DAYS and value is not None and value > 0:
            latest[company.symbol] = (day, value)

    industries, sectors = defaultdict(dict), defaultdict(dict)
    industry_sizes, sector_sizes = defaultdict(set), defaultdict(set)
    for company in companies:
        key = (company.sector, company.industry)
        industry_sizes[key].add(company.cik)
        sector_sizes[company.sector].add(company.cik)
        if company.symbol in latest:
            value = latest[company.symbol][1]
            industries[key].setdefault(company.cik, value)
            sectors[company.sector].setdefault(company.cik, value)

    comparisons = {}
    for company in companies:
        symbol = company.symbol
        item = {"day": None, "pe": None, "group": None, "count": None,
                "size": None, "median": None, "difference": None, "label": "Unknown"}
        if symbol in observed:
            day, value = observed[symbol]
            item["day"] = day
            if (as_of - day).days <= FRESH_DAYS and value is not None and value <= 0:
                item["label"] = "Not meaningful"
        if symbol in latest:
            day, pe = latest[symbol]
            key = (company.sector, company.industry)
            peers = industries[key] if company.industry else {}
            group, size = "Industry", len(industry_sizes[key])
            if len(peers) < MIN_PEERS:
                peers, group = sectors[company.sector], "Sector"
                size = len(sector_sizes[company.sector])
            item.update(day=day, pe=float(pe), group=group, count=len(peers), size=size)
            if len(peers) >= MIN_PEERS:
                middle = median(peers.values())
                difference = (pe / middle - 1) * 100
                label = ("Below peer median" if difference <= -20 else
                         "Above peer median" if difference >= 20 else "Near peer median")
                item.update(median=float(middle), difference=float(difference), label=label)
        comparisons[symbol] = item
    return comparisons


def valuation_screen(
    companies: Sequence[Company], passing: set[str], snapshots: Mapping[str, dict], as_of: date
) -> list[dict]:
    """Use trailing P/E for the label and forward P/E as a separate cross-check."""
    trailing = _compare(companies, snapshots, as_of, "trailing_pe", "trailing_observed_on")
    forward = _compare(companies, snapshots, as_of, "forward_pe", "observed_on")
    result = []
    for company in companies:
        if company.symbol not in passing:
            continue
        t, f = trailing[company.symbol], forward[company.symbol]
        result.append({
            "Symbol": company.symbol, "Company": company.name, "Sector": company.sector,
            "Industry": company.industry, "Trailing observed on": t["day"],
            "Trailing P/E": t["pe"], "Trailing peer group": t["group"],
            "Trailing peer count": t["count"], "Trailing group size": t["size"],
            "Peer trailing P/E": t["median"], "Trailing vs peer (%)": t["difference"],
            "Valuation": t["label"], "Forward observed on": f["day"], "Forward P/E": f["pe"],
            "Forward peer group": f["group"], "Forward peer count": f["count"],
            "Forward group size": f["size"], "Peer forward P/E": f["median"],
            "Forward vs peer (%)": f["difference"],
        })
    return result

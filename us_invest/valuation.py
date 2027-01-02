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


def _observation(row, value_key, date_key, as_of):
    day, value = row.get(date_key), finite_pe(row.get(value_key))
    if day is None or day > as_of:
        return None, None, False
    fresh = (as_of - day).days <= FRESH_DAYS
    return day, value, fresh


def valuation_screen(
    companies: Sequence[Company], passing: set[str], snapshots: Mapping[str, dict], as_of: date
) -> list[dict]:
    """Compare both multiples against the same issuers, using trailing P/E for labels."""
    observations = {}
    industries, sectors = defaultdict(dict), defaultdict(dict)
    industry_sizes, sector_sizes = defaultdict(set), defaultdict(set)
    for company in companies:
        key = (company.sector, company.industry)
        industry_sizes[key].add(company.cik)
        sector_sizes[company.sector].add(company.cik)
        row = snapshots.get(company.symbol, {})
        trailing = _observation(row, "trailing_pe", "trailing_observed_on", as_of)
        forward = _observation(row, "forward_pe", "observed_on", as_of)
        observations[company.symbol] = trailing, forward
        if all(fresh and value is not None and value > 0 for _, value, fresh in (trailing, forward)):
            pair = trailing[1], forward[1]
            industries[key].setdefault(company.cik, pair)
            sectors[company.sector].setdefault(company.cik, pair)

    result = []
    for company in companies:
        if company.symbol not in passing:
            continue
        trailing, forward = observations[company.symbol]
        td, tp, tf = trailing
        fd, fp, ff = forward
        item = {
            "Symbol": company.symbol, "Company": company.name, "Sector": company.sector,
            "Industry": company.industry, "Trailing observed on": td,
            "Trailing P/E": float(tp) if tf and tp is not None and tp > 0 else None,
            "Peer group": None, "Peer count": None, "Peer group size": None,
            "Peer trailing P/E": None, "Trailing vs peer (%)": None, "Valuation": "Unknown",
            "Forward observed on": fd,
            "Forward P/E": float(fp) if ff and fp is not None and fp > 0 else None,
            "Peer forward P/E": None, "Forward vs peer (%)": None,
        }
        if tf and tp is not None and tp <= 0:
            item["Valuation"] = "Not meaningful"
        # A shared comparison requires both fresh positive multiples for the subject too.
        if not (tf and ff and tp is not None and fp is not None and tp > 0 and fp > 0):
            result.append(item)
            continue
        key = (company.sector, company.industry)
        peers = industries[key] if company.industry else {}
        group, size = "Industry", len(industry_sizes[key])
        if len(peers) < MIN_PEERS:
            peers, group = sectors[company.sector], "Sector"
            size = len(sector_sizes[company.sector])
        item.update({"Peer group": group, "Peer count": len(peers), "Peer group size": size})
        if len(peers) >= MIN_PEERS:
            trailing_median = median(pair[0] for pair in peers.values())
            forward_median = median(pair[1] for pair in peers.values())
            trailing_diff = (tp / trailing_median - 1) * 100
            forward_diff = (fp / forward_median - 1) * 100
            label = ("Below peer median" if trailing_diff <= -20 else
                     "Above peer median" if trailing_diff >= 20 else "Near peer median")
            item.update({"Peer trailing P/E": float(trailing_median),
                         "Trailing vs peer (%)": float(trailing_diff), "Valuation": label,
                         "Peer forward P/E": float(forward_median), "Forward vs peer (%)": float(forward_diff)})
        result.append(item)
    return result

"""Read annual SEC Company Facts and calculate financial health checks."""
from __future__ import annotations

import csv
import re
import time
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Mapping, Sequence

import requests

UNIVERSE_PATH = Path(__file__).parent / "data" / "sp500_2026-12-31.csv"
UNIVERSE_VERSION = "sp500_2026-12-31"
BATCH_SIZE = 50
FIELDS = ("revenue", "net_income", "operating_cash_flow", "capex")
TAGS = {
    "revenue": ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet"),
    "net_income": ("NetIncomeLoss",),
    "operating_cash_flow": ("NetCashProvidedByUsedInOperatingActivities",),
    "capex": ("PaymentsToAcquirePropertyPlantAndEquipment",),
}


class FinancialError(RuntimeError):
    """Safe message for collection or configuration failures."""


@dataclass(frozen=True)
class Company:
    symbol: str
    name: str
    sector: str
    cik: str


@dataclass(frozen=True)
class AnnualFinancials:
    fiscal_start: date
    fiscal_end: date
    revenue: Decimal | None
    net_income: Decimal | None
    operating_cash_flow: Decimal | None
    capex: Decimal | None
    provenance: dict[str, dict[str, str]]
    currency: str = "USD"


@dataclass(frozen=True)
class Health:
    status: str
    profitable_years: int
    positive_ocf_years: int
    positive_fcf_years: int
    latest_fcf: Decimal | None
    reasons: tuple[str, ...]


def load_universe(path: Path = UNIVERSE_PATH) -> list[Company]:
    """Load the frozen snapshot in ticker order. Positions are one based."""
    try:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        companies = []
        seen = set()
        for row in rows:
            symbol = row["Symbol"].strip().upper()
            cik = row["CIK"].strip()
            sector = row["GICS Sector"].strip()
            name = row["Security"].strip()
            if not re.fullmatch(r"[A-Z0-9][A-Z0-9.-]*", symbol):
                raise ValueError("invalid ticker")
            if not cik.isdigit() or int(cik) <= 0 or not sector or not name or symbol in seen:
                raise ValueError("invalid company")
            seen.add(symbol)
            companies.append(Company(symbol, name, sector, f"{int(cik):010d}"))
        if not companies:
            raise ValueError("empty universe")
        return sorted(companies, key=lambda company: company.symbol)
    except (OSError, KeyError, TypeError, ValueError):
        raise FinancialError("Could not read the stock universe snapshot") from None


def select_batch(companies: Sequence[Company], label: str) -> list[Company]:
    """Select an inclusive block of 50, with a short final block allowed."""
    match = re.fullmatch(r"([1-9]\d*)-([1-9]\d*)", label)
    if not match:
        raise FinancialError("Invalid batch. Use a range such as 1-50 or 51-100.")
    first, last = map(int, match.groups())
    if first != ((first - 1) // BATCH_SIZE) * BATCH_SIZE + 1:
        raise FinancialError("Batch must start at a block boundary.")
    if last != first + BATCH_SIZE - 1 or first > len(companies):
        raise FinancialError("Batch is outside the stock universe.")
    return list(companies[first - 1:min(last, len(companies))])


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    try:
        result = Decimal(str(value))
        return result if result.is_finite() else None
    except InvalidOperation:
        return None


def has_annual_filing_facts(payload: Mapping[str, Any]) -> bool:
    """Check all taxonomies for annual filings, even unsupported tags or currencies."""
    facts = payload.get("facts", {})
    if not isinstance(facts, dict):
        return False
    for taxonomy in facts.values():
        if not isinstance(taxonomy, dict):
            continue
        for tag in taxonomy.values():
            units = tag.get("units", {}) if isinstance(tag, dict) else {}
            if not isinstance(units, dict):
                continue
            for entries in units.values():
                if isinstance(entries, list) and any(
                    isinstance(entry, dict) and entry.get("form") in {"10-K", "10-K/A"}
                    for entry in entries
                ):
                    return True
    return False


def parse_company_facts(payload: Mapping[str, Any]) -> list[AnnualFinancials]:
    """Select annual USD facts by fiscal dates, retaining the latest filed fact."""
    facts = payload.get("facts")
    gaap = facts.get("us-gaap") if isinstance(facts, dict) else None
    if not isinstance(gaap, dict):
        return []
    # candidates[end][field] contains start, filed, accession, priority, value, tag, form.
    candidates: dict[date, dict[str, list[tuple]]] = {}
    for field, tags in TAGS.items():
        for priority, tag in enumerate(tags):
            entry = gaap.get(tag)
            units = entry.get("units") if isinstance(entry, dict) else None
            facts = units.get("USD", []) if isinstance(units, dict) else []
            if not isinstance(facts, list):
                continue
            for fact in facts:
                if not isinstance(fact, dict) or fact.get("form") not in {"10-K", "10-K/A"}:
                    continue
                try:
                    start = date.fromisoformat(fact["start"])
                    end = date.fromisoformat(fact["end"])
                    filed = date.fromisoformat(fact["filed"])
                    accession = fact["accn"]
                    value = _decimal(fact.get("val"))
                except (KeyError, TypeError, ValueError):
                    continue
                if not (330 <= (end - start).days <= 400 and end <= filed):
                    continue
                if value is None or not isinstance(accession, str) or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
                    continue
                candidates.setdefault(end, {}).setdefault(field, []).append(
                    (start, filed, accession, priority, value, tag, fact["form"])
                )
    # Exclude conflicting periods before selecting the latest five usable years.
    valid_ends = [
        end for end in sorted(candidates, reverse=True)
        if len({item[0] for items in candidates[end].values() for item in items}) == 1
    ]
    years = []
    for end in valid_ends[:5]:
        by_field = candidates[end]
        start = next(iter(by_field.values()))[0][0]
        values: dict[str, Decimal | None] = {}
        provenance = {}
        for field in FIELDS:
            items = by_field.get(field, [])
            if not items:
                values[field] = None
                continue
            best = max(items, key=lambda item: (item[1], item[2], -item[3]))
            matching = [item for item in items if (item[1], item[2], item[3]) == (best[1], best[2], best[3])]
            if len({item[4] for item in matching}) != 1:
                values[field] = None
                continue
            _, filed, accession, _, value, tag, form = best
            values[field] = value
            provenance[field] = {
                "tag": tag, "accession": accession, "filed": filed.isoformat(),
                "form": form, "start": start.isoformat(),
            }
            # An invalid restatement supersedes an older positive value.
            if field == "capex" and value < 0:
                values[field] = None
                provenance[field]["issue"] = "negative capex"
        years.append(AnnualFinancials(start, end, **values, provenance=provenance))
    return years


def free_cash_flow(row: Mapping[str, Any]) -> Decimal | None:
    ocf, capex = row.get("operating_cash_flow"), row.get("capex")
    if ocf is None or capex is None or capex < 0:
        return None
    return ocf - capex


def assess_health(rows: Sequence[Mapping[str, Any]], sector: str) -> Health:
    """Evaluate the latest five comparable stored fiscal years."""
    if sector.casefold() == "financials":
        return Health("Separate review", 0, 0, 0, None, ("Financial companies need sector specific checks.",))
    ordered = sorted(rows, key=lambda row: row["fiscal_end"], reverse=True)[:5]
    profits = sum(row.get("net_income") is not None and row["net_income"] > 0 for row in ordered)
    ocfs = sum(row.get("operating_cash_flow") is not None and row["operating_cash_flow"] > 0 for row in ordered)
    fcfs = [free_cash_flow(row) for row in ordered]
    positives = sum(value is not None and value > 0 for value in fcfs)
    latest = fcfs[0] if fcfs else None
    if len(ordered) != 5 or any(row.get("net_income") is None or fcf is None for row, fcf in zip(ordered, fcfs)):
        return Health("Unknown", profits, ocfs, positives, latest, ("Five complete fiscal years are required.",))
    ends = [row["fiscal_end"] for row in ordered]
    # Retailers often use 52/53-week years that cross calendar boundaries.
    if any(not 350 <= (a - b).days <= 380 for a, b in zip(ends, ends[1:])):
        return Health("Unknown", profits, ocfs, positives, latest, ("Fiscal years are not consecutive.",))
    reasons = []
    if profits < 5:
        reasons.append("Net income must be positive in 5 of 5 years.")
    if ocfs < 4:
        reasons.append("Operating cash flow must be positive in at least 4 of 5 years.")
    if positives < 4:
        reasons.append("Free cash flow must be positive in at least 4 of 5 years.")
    if latest is None or latest <= 0:
        reasons.append("Latest free cash flow must be positive.")
    return Health("Review" if reasons else "Pass", profits, ocfs, positives, latest, tuple(reasons))


class SecClient:
    """Rate limited SEC client. Never include the contact header in errors."""

    def __init__(self, user_agent: str, session=None, *, interval: float = 0.6):
        if not user_agent or "@" not in user_agent:
            raise FinancialError("SEC_USER_AGENT must identify the application and a contact email.")
        self.session = session or requests.Session()
        self.headers = {"User-Agent": user_agent, "Accept-Encoding": "gzip, deflate"}
        self.interval = max(interval, 0.6)
        self.last_request = 0.0

    def company_facts(self, cik: str) -> dict:
        if not re.fullmatch(r"\d{10}", cik):
            raise FinancialError("Invalid SEC CIK.")
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
        for attempt in range(4):
            wait = self.interval - (time.monotonic() - self.last_request)
            if wait > 0:
                time.sleep(wait)
            self.last_request = time.monotonic()
            try:
                response = self.session.get(url, headers=self.headers, timeout=30)
            except requests.RequestException:
                if attempt < 3:
                    time.sleep(min(2 ** attempt, 8))
                    continue
                raise FinancialError("SEC request failed.") from None
            if response.status_code == 200:
                try:
                    payload = response.json()
                except ValueError:
                    raise FinancialError("SEC returned invalid JSON.") from None
                if not isinstance(payload, dict) or not isinstance(payload.get("facts"), dict):
                    raise FinancialError("SEC returned no company facts.")
                return payload
            if response.status_code not in {429, 500, 502, 503, 504}:
                raise FinancialError(f"SEC returned HTTP {response.status_code}.")
            if attempt < 3:
                time.sleep(min(2 ** attempt, 8))
        raise FinancialError("SEC request failed after retries.")

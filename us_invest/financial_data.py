"""Read annual SEC Company Facts and calculate financial health checks."""
from __future__ import annotations

import csv
import re
import time
from dataclasses import dataclass, field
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
SECTOR_TAGS = {
    "assets": ("Assets", "instant"),
    "equity": ("StockholdersEquity", "instant"),
    "claims_incurred": (("PolicyholderBenefitsAndClaimsIncurredNet",
                         "IncurredClaimsPropertyCasualtyAndLiability"), "duration"),
    "premiums_earned": (("PremiumsEarnedNet", "PremiumsEarnedNetPropertyAndCasualty"), "duration"),
}


class FinancialError(RuntimeError):
    """Safe message for collection or configuration failures."""


@dataclass(frozen=True)
class Company:
    symbol: str
    name: str
    sector: str
    cik: str
    industry: str = ""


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
    sector_metrics: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass(frozen=True)
class Health:
    status: str
    profitable_years: int
    positive_ocf_years: int
    positive_fcf_years: int
    latest_fcf: Decimal | None
    reasons: tuple[str, ...]
    checks: tuple[str, ...] = ()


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
            companies.append(Company(symbol, name, sector, f"{int(cik):010d}",
                                     row.get("GICS Sub-Industry", "").strip()))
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


def _sector_metrics(gaap: Mapping[str, Any], start: date, end: date) -> dict[str, dict[str, str]]:
    """Read USD metrics for the same fiscal end, retaining filing provenance."""
    result = {}
    for name, (tags, period) in SECTOR_TAGS.items():
        tags = (tags,) if isinstance(tags, str) else tags
        facts = []
        for tag in tags:
            entry = gaap.get(tag)
            units = entry.get("units", {}) if isinstance(entry, dict) else {}
            values = units.get("USD", []) if isinstance(units, dict) else []
            if isinstance(values, list):
                facts.extend((tag, fact) for fact in values)
        candidates = []
        for tag, fact in facts:
            if not isinstance(fact, dict) or fact.get("form") not in {"10-K", "10-K/A"}:
                continue
            try:
                filed = date.fromisoformat(fact["filed"])
                accession = fact["accn"]
                value = _decimal(fact.get("val"))
                if fact.get("end") != end.isoformat() or filed < end or value is None:
                    continue
                if period == "instant" and fact.get("start"):
                    continue
                if period == "duration" and fact.get("start") != start.isoformat():
                    continue
                if not isinstance(accession, str) or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", accession):
                    continue
                candidates.append((tags.index(tag), filed, accession, value, fact["form"], tag))
            except (KeyError, TypeError, ValueError):
                continue
        if not candidates:
            continue
        priority, filed, accession, value, form, tag = max(
            candidates, key=lambda item: (item[1], item[2], -item[0]))
        if len({item[3] for item in candidates if item[:3] == (priority, filed, accession)}) != 1:
            continue
        result[name] = {"value": str(value), "tag": tag, "filed": filed.isoformat(),
                        "accession": accession, "form": form}
    return result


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
        years.append(AnnualFinancials(start, end, **values, provenance=provenance,
                                      sector_metrics=_sector_metrics(gaap, start, end)))
    return years


def free_cash_flow(row: Mapping[str, Any]) -> Decimal | None:
    ocf, capex = row.get("operating_cash_flow"), row.get("capex")
    if ocf is None or capex is None or capex < 0:
        return None
    return ocf - capex


def financial_profile(industry: str) -> str:
    name = industry.casefold()
    if name in {"diversified banks", "regional banks"}:
        return "bank"
    if name in {"property & casualty insurance", "life & health insurance",
                "multi-line insurance", "reinsurance"}:
        return "insurance"
    if name in {"asset management & custody banks", "insurance brokers",
                "financial exchanges & data", "transaction & payment processing services"}:
        return "fee"
    return "other"


def _metric(row: Mapping[str, Any], name: str) -> Decimal | None:
    try:
        value = Decimal(str(row["sector_metrics"][name]["value"]))
        return value if value.is_finite() else None
    except (KeyError, TypeError, InvalidOperation):
        return None


def _financial_health(ordered: Sequence[Mapping[str, Any]], industry: str) -> Health:
    profile = financial_profile(industry)
    if profile == "other":
        return Health("Separate review", 0, 0, 0, None, ("This financial industry needs separate checks.",))
    if profile == "fee":
        return assess_health(ordered, "Industrials")
    if len(ordered) != 5 or any(not 350 <= (a["fiscal_end"] - b["fiscal_end"]).days <= 380
                                for a, b in zip(ordered, ordered[1:])):
        return Health("Unknown", 0, 0, 0, None, ("Five consecutive fiscal years are required.",))
    income = [row.get("net_income") for row in ordered]
    equity = [_metric(row, "equity") for row in ordered]
    assets = [_metric(row, "assets") for row in ordered]
    profits = sum(value is not None and value > 0 for value in income)
    if any(value is None for value in income + equity) or (profile == "bank" and any(
        value is None or value <= 0 for value in assets
    )):
        return Health("Unknown", profits, 0, 0, None,
                      ("Five years of net income and equity are required, plus positive assets for banks.",))
    checks = [f"Positive net income: {profits}/5 years (requires 4/5 and latest positive)."]
    reasons = []
    if profits < 4 or income[0] <= 0:
        reasons.append("Net income must be positive in at least 4/5 years and in the latest year.")
    if profile == "bank":
        ratios = [e / a for e, a in zip(equity, assets)]
        count = sum(r >= Decimal("0.05") for r in ratios)
        checks.append(f"Book equity/assets: latest {ratios[0]:.1%}; at least 5% in {count}/5 years.")
        if count < 4 or ratios[0] < Decimal("0.05"):
            reasons.append("Book equity/assets must be at least 5% in 4/5 years and the latest year.")
    else:
        if any(e <= 0 for e in equity):
            reasons.append("Book equity must be positive in all five years.")
        returns = [i / e if e > 0 else None for i, e in zip(income, equity)]
        count = sum(r is not None and r >= Decimal("0.05") for r in returns)
        latest = f"{returns[0]:.1%}" if returns[0] is not None else "n/a"
        checks.append(f"Net income/year-end equity: latest {latest}; at least 5% in {count}/5 years.")
        if count < 4 or returns[0] is None or returns[0] < Decimal("0.05"):
            reasons.append("Net income/year-end equity must be at least 5% in 4/5 years and the latest year.")
        if industry.casefold() == "property & casualty insurance":
            claims = [_metric(row, "claims_incurred") for row in ordered]
            premiums = [_metric(row, "premiums_earned") for row in ordered]
            if any(v is None for v in claims) or any(v is None or v <= 0 for v in premiums):
                return Health("Unknown", profits, 0, 0, None,
                              ("Five years of claims and positive earned premiums are required.",),
                              tuple(checks))
            ratios = [c / p for c, p in zip(claims, premiums)]
            count = sum(0 <= r < 1 for r in ratios)
            checks.append(f"Claims/earned premiums: latest {ratios[0]:.1%}; below 100% in {count}/5 years (excludes expenses).")
            if count < 4 or not 0 <= ratios[0] < 1:
                reasons.append("Claims/earned premiums must be between 0% and 100% (exclusive of 100%) in 4/5 years and the latest year.")
    return Health("Review" if reasons else "Pass", profits, 0, 0, None, tuple(reasons), tuple(checks))


def assess_health(rows: Sequence[Mapping[str, Any]], sector: str, industry: str = "") -> Health:
    """Evaluate the latest five comparable stored fiscal years."""
    ordered = sorted(rows, key=lambda row: row["fiscal_end"], reverse=True)[:5]
    if sector.casefold() == "financials":
        return _financial_health(ordered, industry)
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

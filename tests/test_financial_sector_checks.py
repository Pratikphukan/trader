from datetime import date
from decimal import Decimal

import pytest

from us_invest.financial_data import assess_health, parse_company_facts
from us_invest.financial_data import Company
from us_invest.financial_store import upsert_annual


def rows(**overrides):
    values = {"assets": "1000", "equity": "100", "claims_incurred": "60", "premiums_earned": "100"}
    values.update(overrides)
    return [{"fiscal_end": date(y, 12, 31), "net_income": Decimal(10),
             "sector_metrics": {k: {"value": v} for k, v in values.items()}}
            for y in range(2021, 2026)]


def test_bank_checks_use_book_capital_and_income():
    data = rows()
    result = assess_health(data, "Financials", "Regional Banks")
    assert result.status == "Pass"
    assert "Book equity/assets" in result.checks[1]
    data[-1]["sector_metrics"]["equity"]["value"] = "20"
    assert assess_health(data, "Financials", "Diversified Banks").status == "Review"
    del data[-1]["sector_metrics"]["assets"]
    assert assess_health(data, "Financials", "Diversified Banks").status == "Unknown"


def test_insurer_checks_and_missing_claims():
    data = rows()
    result = assess_health(data, "Financials", "Property & Casualty Insurance")
    assert result.status == "Pass"
    assert "excludes expenses" in result.checks[-1]
    data[-1]["sector_metrics"]["claims_incurred"]["value"] = "110"
    assert assess_health(data, "Financials", "Property & Casualty Insurance").status == "Review"
    del data[-1]["sector_metrics"]["claims_incurred"]
    assert assess_health(data, "Financials", "Property & Casualty Insurance").status == "Unknown"
    assert assess_health(data, "Financials", "Life & Health Insurance").status == "Pass"


def test_other_profiles_and_nonconsecutive_years():
    data = rows()
    assert assess_health(data, "Financials", "Investment Banking & Brokerage").status == "Separate review"
    data[0]["fiscal_end"] = date(2018, 12, 31)
    assert assess_health(data, "Financials", "Regional Banks").status == "Unknown"


def test_sector_facts_use_matching_period_and_latest_filing():
    def fact(value, filed="2026-02-01", **extra):
        return {"end": "2025-12-31", "filed": filed, "val": value,
                "accn": "0000000001-26-000001", "form": "10-K", **extra}

    payload = {"facts": {"us-gaap": {
        "NetIncomeLoss": {"units": {"USD": [fact(10, start="2025-01-01")]}},
        "Assets": {"units": {"USD": [fact(1000), fact(9999, start="2025-01-01")]}},
        "StockholdersEquity": {"units": {"USD": [
            fact(100), fact(110, "2026-03-01", form="10-K/A", accn="0000000001-26-000002")]}},
        "PremiumsEarnedNet": {"units": {"USD": [fact(100, start="2024-01-01")]}},
    }}}
    year = parse_company_facts(payload)[0]
    assert year.sector_metrics["assets"]["value"] == "1000"
    assert year.sector_metrics["equity"]["value"] == "110"
    assert year.sector_metrics["equity"]["form"] == "10-K/A"
    assert "premiums_earned" not in year.sector_metrics


def test_insurance_tag_fallbacks_are_retained():
    def fact(value):
        return {"start": "2025-01-01", "end": "2025-12-31", "filed": "2026-02-01",
                "accn": "0000000001-26-000001", "form": "10-K", "val": value}

    payload = {"facts": {"us-gaap": {
        "NetIncomeLoss": {"units": {"USD": [fact(10)]}},
        "IncurredClaimsPropertyCasualtyAndLiability": {"units": {"USD": [fact(60)]}},
        "PremiumsEarnedNetPropertyAndCasualty": {"units": {"USD": [fact(100)]}},
    }}}
    metrics = parse_company_facts(payload)[0].sector_metrics
    assert metrics["claims_incurred"]["tag"] == "IncurredClaimsPropertyCasualtyAndLiability"
    assert metrics["premiums_earned"]["value"] == "100"


def test_financial_updates_do_not_require_capex_and_merge_metrics():
    class Cursor:
        rowcount = 0

        def __init__(self):
            self.statements = []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, sql, params):
            self.statements.append(sql)
            self.rowcount = int("update us_company_financials as t" in sql)

    class Connection:
        def __init__(self):
            self.cur = Cursor()

        def cursor(self):
            return self.cur

        def commit(self):
            pass

    payload = {"facts": {"us-gaap": {
        "NetIncomeLoss": {"units": {"USD": [{
            "start": "2025-01-01", "end": "2025-12-31", "filed": "2026-02-01",
            "accn": "0000000001-26-000001", "form": "10-K", "val": 10}]}},
        "Assets": {"units": {"USD": [{
            "end": "2025-12-31", "filed": "2026-02-01",
            "accn": "0000000001-26-000001", "form": "10-K", "val": 1000}]}},
    }}}
    conn = Connection()
    assert upsert_annual(conn, Company("BANK", "Bank", "Financials", "0000000001", "Regional Banks"),
                         parse_company_facts(payload)) == 1
    assert "excluded.net_income is not null" in conn.cur.statements[0].split("where", 1)[1]
    assert "excluded.capex is not null" not in conn.cur.statements[0]
    assert "jsonb_each" in conn.cur.statements[1]
    assert "filed" in conn.cur.statements[1]


@pytest.mark.parametrize("industry", [
    "Asset Management & Custody Banks", "Insurance Brokers",
    "Financial Exchanges & Data", "Transaction & Payment Processing Services",
    "Investment Banking & Brokerage",
])
def test_fee_based_financials_use_full_cash_flow_update(industry):
    class Cursor:
        rowcount = 1

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, sql, params):
            self.sql = sql

    class Connection:
        def __init__(self):
            self.cur = Cursor()

        def cursor(self):
            return self.cur

        def commit(self):
            pass

    def fact(value):
        return {"start": "2025-01-01", "end": "2025-12-31", "filed": "2026-03-01",
                "accn": "0000000001-26-000002", "form": "10-K/A", "val": value}

    payload = {"facts": {"us-gaap": {
        tag: {"units": {"USD": [fact(value)]}} for tag, value in {
            "RevenueFromContractWithCustomerExcludingAssessedTax": 100,
            "NetIncomeLoss": 20, "NetCashProvidedByUsedInOperatingActivities": 30,
            "PaymentsToAcquirePropertyPlantAndEquipment": 10,
        }.items()
    }}}
    conn = Connection()
    assert upsert_annual(conn, Company("TEST", "Test", "Financials", "0000000001", industry),
                         parse_company_facts(payload)) == 1
    guard = conn.cur.sql.split("where", 1)[1]
    assert "excluded.operating_cash_flow is not null" in guard
    assert "excluded.capex is not null" in guard
    assert "provenance->'operating_cash_flow'->>'filed'" in guard
    assert "provenance->'capex'->>'filed'" in guard
    assert "operating_cash_flow = excluded.operating_cash_flow" in conn.cur.sql
    assert "capex = excluded.capex" in conn.cur.sql
    assert "revenue = case when" in conn.cur.sql

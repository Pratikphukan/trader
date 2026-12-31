from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from us_invest import financial_store
from us_invest.financial_data import (
    Company, FinancialError, SecClient, assess_health, free_cash_flow, load_universe,
    parse_company_facts, select_batch,
)
from us_invest.financial_health import main


TAGS = {
    "RevenueFromContractWithCustomerExcludingAssessedTax": 120,
    "NetIncomeLoss": 20,
    "NetCashProvidedByUsedInOperatingActivities": 30,
    "PaymentsToAcquirePropertyPlantAndEquipment": 10,
}


def facts():
    return {"facts": {"us-gaap": {
        tag: {"units": {"USD": [
            {"start": f"{year}-01-01", "end": f"{year}-12-31", "val": value,
             "form": "10-K", "filed": f"{year + 1}-02-10",
             "accn": f"0000000001-{str(year + 1)[-2:]}-000001"}
            for year in range(2020, 2026)
        ]}} for tag, value in TAGS.items()
    }}}


def health_rows():
    return [{"fiscal_end": date(y, 12, 31), "net_income": Decimal(20),
             "operating_cash_flow": Decimal(30), "capex": Decimal(10)}
            for y in range(2021, 2026)]


def test_snapshot_and_batches():
    universe = load_universe()
    assert len(universe) > 500
    assert len({c.symbol for c in universe}) == len(universe)
    assert select_batch(universe, "1-50") == universe[:50]
    assert select_batch(universe, "51-100") == universe[50:100]
    assert select_batch(universe, "501-550") == universe[500:]
    for label in ("0-49", "2-51", "1-49", "51-150", "551-600", "all"):
        with pytest.raises(FinancialError):
            select_batch(universe, label)


def test_annual_facts_restated_and_quarters_ignored():
    payload = facts()
    income = payload["facts"]["us-gaap"]["NetIncomeLoss"]["units"]["USD"]
    income.extend([
        {"start": "2025-01-01", "end": "2025-12-31", "val": 24, "form": "10-K/A",
         "filed": "2026-04-01", "accn": "0000000001-26-000002"},
        {"start": "2025-10-01", "end": "2025-12-31", "val": 99, "form": "10-K",
         "filed": "2026-02-10", "accn": "0000000001-26-000001"},
    ])
    years = parse_company_facts(payload)
    assert len(years) == 5
    assert years[0].fiscal_end == date(2025, 12, 31)
    assert years[0].net_income == Decimal(24)
    assert years[0].provenance["net_income"]["form"] == "10-K/A"
    assert years[-1].fiscal_end.year == 2021


def test_missing_or_ambiguous_facts_do_not_become_zero():
    payload = facts()
    gaap = payload["facts"]["us-gaap"]
    del gaap["PaymentsToAcquirePropertyPlantAndEquipment"]
    income = gaap["NetIncomeLoss"]["units"]["USD"]
    income.append({**income[-1], "val": 100})
    years = parse_company_facts(payload)
    assert years[0].capex is None
    assert years[0].net_income is None
    assert parse_company_facts({"facts": {"ifrs-full": {}}}) == []


def test_health_rules_and_missing_data():
    rows = health_rows()
    assert assess_health(rows, "Information Technology").status == "Pass"
    assert free_cash_flow(rows[0]) == Decimal(20)
    rows[-1]["capex"] = Decimal(40)
    result = assess_health(rows, "Industrials")
    assert result.status == "Review" and result.positive_fcf_years == 4
    rows[-1]["capex"] = None
    assert assess_health(rows, "Industrials").status == "Unknown"
    assert assess_health(rows[:4], "Industrials").status == "Unknown"
    assert assess_health(rows, "Financials").status == "Separate review"


def test_zero_is_not_positive_and_years_must_be_consecutive():
    rows = health_rows()
    rows[0]["net_income"] = Decimal(0)
    assert assess_health(rows, "Industrials").status == "Review"
    rows[0]["net_income"] = Decimal(1)
    rows[0]["fiscal_end"] = date(2019, 12, 31)
    assert assess_health(rows, "Industrials").status == "Unknown"


def test_preview_needs_no_secrets(monkeypatch, capsys):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.setattr("us_invest.financial_health.load_dotenv", lambda: None)
    assert main(["--batch", "1-50", "--preview"]) == 0
    assert "stocks: 50" in capsys.readouterr().out


def test_sec_client_retries_without_leaking_contact(monkeypatch):
    class Session:
        def __init__(self):
            self.calls = 0

        def get(self, url, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return SimpleNamespace(status_code=429)
            return SimpleNamespace(status_code=200, json=lambda: facts())

    monkeypatch.setattr("us_invest.financial_data.time.sleep", lambda _: None)
    session = Session()
    assert SecClient("Collector contact@example.com", session).company_facts("0000000001")
    assert session.calls == 2
    with pytest.raises(FinancialError, match="SEC_USER_AGENT"):
        SecClient("")


def test_store_uses_idempotent_guarded_upsert():
    class Cursor:
        rowcount = 1

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, sql, params):
            self.sql = sql
            self.params = params

    class Connection:
        def __init__(self):
            self.cur = Cursor()
            self.committed = False

        def cursor(self):
            return self.cur

        def commit(self):
            self.committed = True

        def rollback(self):
            pass

    conn = Connection()
    company = Company("TEST", "Test", "Industrials", "0000000001")
    assert financial_store.upsert_annual(conn, company, parse_company_facts(facts())[:1]) == 1
    assert conn.committed
    assert "on conflict (cik, fiscal_end)" in conn.cur.sql
    assert "excluded.net_income is not null" in conn.cur.sql
    assert "provenance" in conn.cur.sql



def test_missing_table_is_empty_and_other_database_errors_are_safe():
    class MissingTable(Exception):
        sqlstate = "42P01"

    class Cursor:
        def __init__(self, error):
            self.error = error

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, *args):
            raise self.error

    class Connection:
        def __init__(self, error):
            self.error = error

        def cursor(self):
            return Cursor(self.error)

    assert financial_store.read_company(Connection(MissingTable()), "0000000001") == []
    with pytest.raises(FinancialError, match="Could not read annual financials") as exc:
        financial_store.read_company(Connection(RuntimeError("private connection detail")), "0000000001")
    assert "private connection detail" not in str(exc.value)


def test_week_based_fiscal_years_and_gaps():
    ends = [date(2020, 12, 26), date(2022, 1, 1), date(2022, 12, 31),
            date(2023, 12, 30), date(2024, 12, 28)]
    rows = [{**health_rows()[0], "fiscal_end": end} for end in ends]
    assert assess_health(rows, "Industrials").status == "Pass"
    rows[0]["fiscal_end"] = date(2019, 12, 26)
    assert assess_health(rows, "Industrials").status == "Unknown"


def test_conflicting_period_is_removed_before_limiting_years():
    payload = facts()
    income = payload["facts"]["us-gaap"]["NetIncomeLoss"]["units"]["USD"]
    income.append({**income[-1], "start": "2025-01-02"})
    years = parse_company_facts(payload)
    assert len(years) == 5
    assert years[0].fiscal_end == date(2024, 12, 31)
    assert years[-1].fiscal_end == date(2020, 12, 31)


def test_invalid_capex_restatement_supersedes_older_value():
    payload = facts()
    capex = payload["facts"]["us-gaap"]["PaymentsToAcquirePropertyPlantAndEquipment"]["units"]["USD"]
    capex.append({**capex[-1], "val": -5, "form": "10-K/A",
                  "filed": "2026-04-01", "accn": "0000000001-26-000002"})
    year = parse_company_facts(payload)[0]
    assert year.capex is None
    assert year.provenance["capex"]["issue"] == "negative capex"
    assert year.provenance["capex"]["accession"] == "0000000001-26-000002"


def test_upsert_does_not_require_revenue_for_updates():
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

    conn = Connection()
    payload = facts()
    del payload["facts"]["us-gaap"]["RevenueFromContractWithCustomerExcludingAssessedTax"]
    financial_store.upsert_annual(conn, Company("TEST", "Test", "Industrials", "0000000001"),
                                  parse_company_facts(payload)[:1])
    guard = conn.cur.sql.split("where", 1)[1]
    assert "excluded.revenue is not null" not in guard
    assert "excluded.net_income is not null" in guard
    assert "excluded.operating_cash_flow is not null" in guard
    assert "negative capex" in guard


def test_shared_cik_is_processed_once(monkeypatch, capsys):
    from us_invest import financial_health
    companies = [Company("GOOG", "Alphabet A", "Communication Services", "0001652044"),
                 Company("GOOGL", "Alphabet C", "Communication Services", "0001652044")]
    calls = []
    conn = SimpleNamespace(close=lambda: None)
    monkeypatch.setattr(financial_health, "load_universe", lambda: companies)
    monkeypatch.setattr(financial_health, "load_dotenv", lambda: None)
    monkeypatch.setattr(financial_health, "SecClient", lambda _: SimpleNamespace(company_facts=lambda cik: facts()))
    monkeypatch.setattr(financial_health.store, "connect", lambda _: conn)
    monkeypatch.setattr(financial_health.financial_store, "ensure_table", lambda _: None)
    monkeypatch.setattr(financial_health.financial_store, "upsert_annual",
                        lambda connection, company, years: calls.append(company.symbol) or len(years))
    monkeypatch.setenv("SUPABASE_DB_URL", "test")
    monkeypatch.setenv("SEC_USER_AGENT", "test")
    assert main(["--batch", "1-50"]) == 0
    assert calls == ["GOOG"]
    assert "skipped shared CIK" in capsys.readouterr().out


def test_missing_annual_filing_facts_is_unknown(monkeypatch, capsys):
    from us_invest import financial_health
    companies = [Company("NEW", "New", "Industrials", "0000000001"),
                 Company("OLD", "Old", "Industrials", "0000000002")]
    writes = []
    closed = []
    monkeypatch.setattr(financial_health, "load_universe", lambda: companies)
    monkeypatch.setattr(financial_health, "load_dotenv", lambda: None)
    monkeypatch.setattr(financial_health, "SecClient", lambda _: SimpleNamespace(
        company_facts=lambda cik: {"facts": {}} if cik.endswith("1") else facts()))
    monkeypatch.setattr(financial_health.store, "connect", lambda _: SimpleNamespace(close=lambda: closed.append(True)))
    monkeypatch.setattr(financial_health.financial_store, "ensure_table", lambda _: None)
    monkeypatch.setattr(financial_health.financial_store, "upsert_annual",
                        lambda conn, company, years: writes.append(company.symbol) or len(years))
    monkeypatch.setenv("SUPABASE_DB_URL", "test")
    monkeypatch.setenv("SEC_USER_AGENT", "test")
    assert main(["--batch", "1-50"]) == 0
    output = capsys.readouterr()
    assert "NEW: Unknown" in output.out
    assert "1 issuers have no annual filing facts" in output.out
    assert not output.err
    assert writes == ["OLD"]
    assert closed == [True]


@pytest.mark.parametrize("failure", ["SEC request failed.", "Could not save annual financials."])
def test_collection_errors_still_fail_and_are_logged(monkeypatch, capsys, failure):
    from us_invest import financial_health
    companies = [Company("BAD", "Bad", "Industrials", "0000000001"),
                 Company("GOOD", "Good", "Industrials", "0000000002")]
    writes = []

    def fetch(cik):
        if cik.endswith("1") and failure.startswith("SEC"):
            raise FinancialError(failure)
        return facts()

    def save(conn, company, years):
        if company.symbol == "BAD":
            raise FinancialError(failure)
        writes.append(company.symbol)
        return len(years)

    monkeypatch.setattr(financial_health, "load_universe", lambda: companies)
    monkeypatch.setattr(financial_health, "load_dotenv", lambda: None)
    monkeypatch.setattr(financial_health, "SecClient", lambda _: SimpleNamespace(company_facts=fetch))
    monkeypatch.setattr(financial_health.store, "connect", lambda _: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(financial_health.financial_store, "ensure_table", lambda _: None)
    monkeypatch.setattr(financial_health.financial_store, "upsert_annual", save)
    monkeypatch.setenv("SUPABASE_DB_URL", "test")
    monkeypatch.setenv("SEC_USER_AGENT", "test")
    assert main(["--batch", "1-50"]) == 1
    output = capsys.readouterr()
    assert f"BAD: {failure}" in output.err
    assert "1 companies failed" in output.err
    assert writes == ["GOOD"]


def test_annual_facts_in_unsupported_taxonomy_are_not_missing(monkeypatch, capsys):
    from us_invest import financial_health
    payload = {"facts": {"ifrs-full": {"Revenue": {"units": {"EUR": [{"form": "10-K"}]}}}}}
    monkeypatch.setattr(financial_health, "load_universe",
                        lambda: [Company("TEST", "Test", "Industrials", "0000000001")])
    monkeypatch.setattr(financial_health, "load_dotenv", lambda: None)
    monkeypatch.setattr(financial_health, "SecClient", lambda _: SimpleNamespace(company_facts=lambda _: payload))
    monkeypatch.setattr(financial_health.store, "connect", lambda _: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(financial_health.financial_store, "ensure_table", lambda _: None)
    monkeypatch.setenv("SUPABASE_DB_URL", "test")
    monkeypatch.setenv("SEC_USER_AGENT", "test")
    assert main(["--batch", "1-50"]) == 1
    assert "TEST: No supported annual USD facts found." in capsys.readouterr().err

from datetime import date, timedelta
from decimal import Decimal

import pytest

from us_invest.financial_data import Company, FinancialError
from us_invest.valuation import finite_pe, valuation_screen
from us_invest.valuation_collect import fetch_valuation

DAY = date(2027, 1, 2)


def universe():
    return [Company(f"S{i}", f"Company {i}", "Technology", str(i), "Software") for i in range(1, 7)]


def snapshot(pe, day=DAY):
    return {"observed_on": day, "forward_pe": pe, "trailing_observed_on": day, "trailing_pe": pe}


def test_peer_median_uses_all_issuers_and_only_displays_passing():
    companies = universe()
    data = {c.symbol: snapshot(pe) for c, pe in zip(companies, [5, 10, 10, 10, 10, 20])}
    rows = valuation_screen(companies, {"S1", "S6"}, data, DAY)
    assert [r["Valuation"] for r in rows] == ["Below peer median", "Above peer median"]
    assert rows[0]["Peer trailing P/E"] == 10
    assert rows[0]["Peer count"] == 6
    assert rows[0]["Trailing vs peer (%)"] == -50


def test_stale_missing_negative_and_future_values_are_not_scored():
    companies = universe()
    data = {"S1": snapshot(20, DAY - timedelta(days=15)),
            "S2": snapshot(-2),
            "S3": snapshot(None), "S4": snapshot(10, DAY + timedelta(days=1))}
    rows = valuation_screen(companies, {"S1", "S2", "S3", "S4"}, data, DAY)
    assert [r["Valuation"] for r in rows] == ["Unknown", "Not meaningful", "Unknown", "Unknown"]
    assert rows[0]["Trailing observed on"] == DAY - timedelta(days=15)
    assert rows[1]["Trailing P/E"] is None


def test_sector_fallback_deduplicates_share_classes():
    companies = universe()
    companies[0] = Company("S1", "Company 1", "Technology", "1", "Small industry")
    companies.append(Company("CLASS", "Share class", "Technology", "1", "Small industry"))
    data = {c.symbol: snapshot(10) for c in companies}
    row = valuation_screen(companies, {"S1"}, data, DAY)[0]
    assert row["Peer group"] == "Sector"
    assert row["Peer count"] == 6
    assert "Own median P/E" not in row


def test_insufficient_peers_stays_unknown():
    companies = universe()[:2]
    rows = valuation_screen(companies, {"S1"}, {"S1": snapshot(12)}, DAY)
    assert rows[0]["Valuation"] == "Unknown"
    assert rows[0]["Trailing P/E"] == 12


def test_partial_peer_group_reports_full_issuer_count():
    companies = [Company(f"S{i}", f"Company {i}", "Technology", str(i), "Software") for i in range(22)]
    companies.append(Company("CLASS", "Share class", "Technology", "0", "Software"))
    data = {c.symbol: snapshot(10) for c in companies[:8]}
    data["CLASS"] = snapshot(10)
    row = valuation_screen(companies, {"S0"}, data, DAY)[0]
    assert row["Peer group"] == "Industry"
    assert row["Peer count"] == 8
    assert row["Peer group size"] == 22


def test_null_snapshot_does_not_advance_stored_observation():
    from us_invest import valuation_store

    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, sql, params):
            self.sql, self.params = sql, params

    class Connection:
        def __init__(self):
            self.cur = Cursor()

        def cursor(self):
            return self.cur

        def commit(self):
            pass

    conn = Connection()
    valuation_store.save_snapshot(conn, "TEST", DAY, None)
    assert "excluded.forward_pe is not null" in conn.cur.sql
    assert "excluded.trailing_pe is not null" in conn.cur.sql
    assert "excluded.observed_on >= us_valuation_snapshots.observed_on" in conn.cur.sql
    assert conn.cur.params == ("TEST", DAY, None, None, None)


@pytest.mark.parametrize("value", [None, float("nan"), float("inf"), True, "bad"])
def test_invalid_multiple_is_missing(value):
    assert finite_pe(value) is None


def test_fetch_maps_share_classes_and_retries():
    calls, sleeps = [], []

    def factory(symbol):
        calls.append(symbol)
        return type("Ticker", (), {"get_info": lambda self: {} if len(calls) == 1 else {"forwardPE": 12.5}})()

    assert fetch_valuation("BRK.B", ticker_factory=factory, sleep=sleeps.append) == (Decimal("12.5"), None)
    assert calls == ["BRK-B", "BRK-B"]
    assert sleeps == [2]


def test_fetch_failure_is_not_treated_as_missing():
    with pytest.raises(FinancialError, match="Yahoo Finance request failed"):
        fetch_valuation("BAD", ticker_factory=lambda _: type("Ticker", (), {"get_info": lambda self: {}})(),
                         sleep=lambda _: None)
    assert fetch_valuation("OK", ticker_factory=lambda _: type("Ticker", (), {
        "get_info": lambda self: {"symbol": "OK"}})()) == (None, None)


def test_collector_preserves_success_and_fails_on_real_errors(monkeypatch, capsys):
    from types import SimpleNamespace
    from us_invest import valuation_collect as collector

    companies = universe()[:3]
    saved = []
    monkeypatch.setattr(collector, "load_universe", lambda: companies)
    monkeypatch.setattr(collector, "load_dotenv", lambda: None)
    monkeypatch.setenv("SUPABASE_DB_URL", "test")
    monkeypatch.setattr(collector.store, "connect", lambda _: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(collector.valuation_store, "ensure_table", lambda _: None)
    monkeypatch.setattr(collector.valuation_store, "save_snapshot",
                        lambda conn, symbol, day, forward, trailing: saved.append((symbol, forward, trailing)))
    monkeypatch.setattr(collector.time, "sleep", lambda _: None)

    def fetch(symbol):
        if symbol == "S2":
            raise FinancialError("Yahoo Finance request failed.")
        return (None, None) if symbol == "S3" else (Decimal(12), Decimal(15))

    monkeypatch.setattr(collector, "fetch_valuation", fetch)
    assert collector.main(["--batch", "1-50"]) == 1
    assert saved == [("S1", Decimal(12), Decimal(15)), ("S3", None, None)]
    assert "S2: Yahoo Finance request failed." in capsys.readouterr().err


def test_valuation_dashboard_renders_and_filters(monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from streamlit.testing.v1 import AppTest
    from us_invest import financial_view

    companies = universe()
    today = datetime.now(timezone.utc).date()
    annual = [{"fiscal_end": date(y, 12, 31), "net_income": 20,
               "operating_cash_flow": 30, "capex": 10} for y in range(2021, 2026)]
    monkeypatch.setattr(financial_view, "load_universe", lambda: companies)
    monkeypatch.setattr(financial_view.store, "connect", lambda _: SimpleNamespace(close=lambda: None))
    monkeypatch.setattr(financial_view.financial_store, "read_screen_rows",
                        lambda conn, ciks: {c.cik: annual for c in companies})
    monkeypatch.setattr(financial_view.valuation_store, "read_snapshots",
                        lambda conn, symbols: {c.symbol: snapshot(10, today) for c in companies})
    app = AppTest.from_string(
        'from us_invest.financial_view import show_financial_health\nshow_financial_health("test")'
    ).run()
    app.radio[0].set_value("Valuation").run()
    assert not app.exception
    assert len(app.dataframe[0].value) == 6
    app.multiselect[0].set_value(["Above peer median"]).run()
    assert app.dataframe[0].value.empty


def test_trailing_drives_label_and_forward_uses_shared_peers():
    companies = universe()
    data = {c.symbol: snapshot(20) for c in companies}
    data["S1"] = {"observed_on": DAY, "forward_pe": 30,
                  "trailing_observed_on": DAY, "trailing_pe": 10}
    row = valuation_screen(companies, {"S1"}, data, DAY)[0]
    assert row["Valuation"] == "Below peer median"
    assert row["Peer trailing P/E"] == 20
    assert row["Trailing vs peer (%)"] == -50
    assert row["Peer forward P/E"] == 20
    assert row["Forward vs peer (%)"] == 50


def test_stale_trailing_does_not_inherit_forward_date_or_peers():
    companies = universe()
    data = {c.symbol: snapshot(20) for c in companies}
    data["S1"] = {"observed_on": DAY, "forward_pe": 12,
                  "trailing_observed_on": DAY - timedelta(days=15), "trailing_pe": 10}
    row = valuation_screen(companies, {"S1"}, data, DAY)[0]
    assert row["Valuation"] == "Unknown"
    assert row["Trailing P/E"] is None
    assert row["Forward P/E"] == 12
    assert row["Peer count"] is None
    assert row["Peer forward P/E"] is None
    assert row["Trailing observed on"] == DAY - timedelta(days=15)


def test_legacy_forward_only_snapshot_remains_visible():
    row = valuation_screen(universe(), {"S1"},
                           {"S1": {"observed_on": DAY, "forward_pe": 12}}, DAY)[0]
    assert row["Valuation"] == "Unknown"
    assert row["Forward P/E"] == 12
    assert row["Trailing P/E"] is None


def test_collector_reads_both_multiples_from_one_response():
    result = fetch_valuation("ABC", ticker_factory=lambda _: type("Ticker", (), {
        "get_info": lambda self: {"forwardPE": 12, "trailingPE": 16}})())
    assert result == (Decimal(12), Decimal(16))


def test_shared_peers_fall_back_to_sector_when_industry_lacks_pairs():
    companies = universe() + [Company("OTHER", "Other", "Technology", "7", "Hardware")]
    data = {c.symbol: snapshot(20) for c in companies}
    data["S1"] = snapshot(10)
    data["S2"]["forward_pe"] = None
    data["S3"]["trailing_observed_on"] = DAY - timedelta(days=15)
    row = valuation_screen(companies, {"S1"}, data, DAY)[0]
    assert row["Peer group"] == "Sector"
    assert row["Peer count"] == 5
    assert row["Peer group size"] == 7
    assert row["Peer trailing P/E"] == row["Peer forward P/E"] == 20


def test_shared_peers_require_both_fresh_positive_values():
    companies = universe()
    data = {c.symbol: snapshot(20) for c in companies}
    data["S2"]["forward_pe"] = -1
    data["S3"]["trailing_pe"] = None
    row = valuation_screen(companies, {"S1"}, data, DAY)[0]
    assert row["Peer group"] == "Sector"
    assert row["Peer count"] == 4
    assert row["Valuation"] == "Unknown"
    assert row["Peer trailing P/E"] is None
    assert row["Peer forward P/E"] is None


def test_shared_issuer_requires_one_symbol_with_both_values():
    companies = universe()[:4] + [Company("CLASS", "Share class", "Technology", "1", "Software")]
    data = {c.symbol: snapshot(20) for c in companies}
    data["S1"]["forward_pe"] = None
    data["CLASS"]["trailing_pe"] = None
    row = valuation_screen(companies, {"S2"}, data, DAY)[0]
    assert row["Peer count"] == 3
    assert row["Peer group size"] == 4
    assert row["Valuation"] == "Unknown"


def test_missing_forward_keeps_trailing_visible_but_comparison_unknown():
    data = {c.symbol: snapshot(20) for c in universe()}
    data["S1"]["forward_pe"] = None
    row = valuation_screen(universe(), {"S1"}, data, DAY)[0]
    assert row["Trailing P/E"] == 20
    assert row["Valuation"] == "Unknown"
    assert row["Peer trailing P/E"] is None

from datetime import date

import pytest
import pandas as pd

from us_invest import store
from us_invest.dashboard import load_history, load_symbols


class FakeConnection:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True


def test_load_symbols_uses_store_and_closes_connection(monkeypatch):
    connection = FakeConnection()
    monkeypatch.setattr(store, "connect", lambda url: connection)
    monkeypatch.setattr(store, "list_symbols", lambda conn: ["MSFT", "SPY"])

    assert load_symbols("postgresql://test/db") == ["MSFT", "SPY"]
    assert connection.closed


def test_load_history_reads_latest_sixty_rows_and_closes_connection(monkeypatch):
    connection = FakeConnection()
    calls = []
    expected = [{"date": date(2026, 12, 24), "symbol": "MSFT", "close": 100.0}]
    monkeypatch.setattr(store, "connect", lambda url: connection)
    monkeypatch.setattr(
        store, "read_recent",
        lambda conn, symbols, days: calls.append((symbols, days)) or expected,
    )

    assert load_history("postgresql://test/db", "msft") == expected
    assert calls == [(["MSFT"], 60)]
    assert connection.closed


def test_dashboard_data_helpers_reject_missing_database_url(monkeypatch):
    def unexpected_connect(_url):
        pytest.fail("database should not be contacted without a URL")

    monkeypatch.setattr(store, "connect", unexpected_connect)

    with pytest.raises(store.StoreError, match="SUPABASE_DB_URL is not set"):
        load_symbols("")
    with pytest.raises(store.StoreError, match="SUPABASE_DB_URL is not set"):
        load_history("", "MSFT")


def test_database_url_prefers_environment_and_falls_back_to_streamlit_secrets(monkeypatch):
    from us_invest import dashboard

    monkeypatch.setattr(dashboard.st, "secrets", {"SUPABASE_DB_URL": "postgresql://cloud/db"})
    monkeypatch.setenv("SUPABASE_DB_URL", "")
    assert dashboard.get_database_url() == "postgresql://cloud/db"

    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://local/db")
    assert dashboard.get_database_url() == "postgresql://local/db"


def test_compare_aligns_dates_and_preserves_missing_values():
    from us_invest.dashboard import _chart_data, _compare_frame

    frames = {
        "AAA": pd.DataFrame({"Date": ["2026-01-01", "2026-01-02", "2026-01-03"],
                             "RSI 14": [40, None, 60]}),
        "BBB": pd.DataFrame({"Date": ["2026-01-02", "2026-01-04"], "RSI 14": [50, 70]}),
        "CCC": pd.DataFrame({"Date": ["2026-01-01"], "RSI 14": [None]}),
    }
    merged, missing = _compare_frame(frames, "RSI 14")
    assert missing == ["CCC"]
    assert list(merged.columns) == ["Date", "AAA", "BBB"]
    assert len(merged) == 4
    assert pd.isna(merged.loc[1, "AAA"])
    data = _chart_data(merged, ["AAA", "BBB"])
    aaa = data[data.Series == "AAA"]
    assert list(aaa.Value) == [40, 60]
    assert list(aaa.Segment) == [0, 1]
    assert list(data[data.Series == "BBB"].Value) == [50, 70]


def test_compare_same_dates_and_empty_measure():
    from us_invest.dashboard import _compare_frame

    frames = {
        symbol: pd.DataFrame({"Date": ["2026-01-01"], "Volume ratio": [value]})
        for symbol, value in [("AAA", 1), ("BBB", 2)]
    }
    merged, missing = _compare_frame(frames, "Volume ratio")
    assert len(merged) == 1
    assert not missing
    empty, missing = _compare_frame(frames, "RSI 14")
    assert empty.empty
    assert missing == ["AAA", "BBB"]


def test_compare_chart_rsi_scale_and_rules():
    from us_invest.dashboard import _build_chart, _chart_data

    frame = pd.DataFrame({"Date": ["2026-01-01"], "AAA": [45]})
    spec = _build_chart(_chart_data(frame, ["AAA"]), rsi=True).to_dict()
    assert spec["layer"][0]["encoding"]["y"]["scale"]["domain"] == [0, 100]
    assert len(spec["layer"]) == 2


def test_compare_tab_selection_and_safe_read_failure(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from us_invest import dashboard

    monkeypatch.setattr(dashboard, "get_database_url", lambda: "test")
    monkeypatch.setattr(dashboard, "load_symbols", lambda _: ["AAA", "BBB", "CCC", "DDD"])
    calls = []

    def history(_, symbol):
        calls.append(symbol)
        if symbol == "CCC":
            raise store.StoreError("could not read indicator history")
        return [{"date": date(2026, 1, 1), "symbol": symbol,
                 "rsi14": None if symbol == "DDD" else 45}]

    monkeypatch.setattr(dashboard, "load_history", history)
    app = AppTest.from_string("from us_invest.dashboard import main\nmain()").run()
    assert not app.exception
    assert any("Pick at least 2" in item.value for item in app.info)
    assert app.multiselect[0].proto.max_selections == 3
    app.multiselect[0].set_value(["AAA", "BBB"]).run()
    assert not app.exception
    assert calls[-2:] == ["AAA", "BBB"]
    app.multiselect[0].set_value(["AAA", "DDD"]).run()
    assert any("No stored RSI 14 data for: DDD" in item.value for item in app.info)
    app.multiselect[0].set_value(["AAA", "CCC"]).run()
    assert not app.exception
    assert any(item.value == "could not read indicator history" for item in app.error)


@pytest.mark.parametrize("read_fails", [True, False])
def test_compare_remains_available_when_selected_stock_cannot_load(monkeypatch, read_fails):
    from streamlit.testing.v1 import AppTest
    from us_invest import dashboard

    monkeypatch.setattr(dashboard, "get_database_url", lambda: "test")
    monkeypatch.setattr(dashboard, "load_symbols", lambda _: ["AAA", "BBB", "CCC"])

    def history(_, symbol):
        if symbol == "AAA":
            if read_fails:
                raise store.StoreError("could not read indicator history")
            return []
        return [{"date": date(2026, 1, 1), "symbol": symbol, "rsi14": 45}]

    monkeypatch.setattr(dashboard, "load_history", history)
    app = AppTest.from_string("from us_invest.dashboard import main\nmain()").run()
    assert not app.exception
    assert [tab.label for tab in app.tabs] == ["Charts", "Data table", "Compare"]
    if read_fails:
        assert any(item.value == "could not read indicator history" for item in app.error)
    else:
        assert any("No saved rows for AAA" in item.value for item in app.info)
    app.multiselect[0].set_value(["BBB", "CCC"]).run()
    assert not app.exception
    assert app.get("vega_lite_chart")

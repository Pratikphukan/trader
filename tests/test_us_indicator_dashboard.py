from datetime import date

import pytest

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

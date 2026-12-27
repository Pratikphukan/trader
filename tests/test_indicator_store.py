from datetime import date

import pytest

from us_invest import store


class FakeCursor:
    def __init__(self, connection):
        self.connection = connection
        self.description = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, sql, params=()):
        self.connection.executed.append((sql, params))

    def executemany(self, sql, values):
        self.connection.executed.append((sql, list(values)))

    def fetchall(self):
        return self.connection.rows


class FakeConnection:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.executed = []
        self.commits = 0

    def cursor(self):
        cursor = FakeCursor(self)
        cursor.description = [
            (name,) for name in (
                "date", "symbol", "close", "sma50", "sma200", "rsi14", "macd",
                "macd_signal", "volume_ratio", "beta", "drawdown_60d",
                "volatility_20d", "fwd_pe", "target_price",
            )
        ]
        return cursor

    def commit(self):
        self.commits += 1


def _row(**overrides):
    row = {
        "date": date(2026, 12, 23),
        "symbol": "MSFT",
        "close": 500.0,
        "sma50": 490.0,
        "sma200": 450.0,
        "rsi14": 55.0,
        "macd": 1.2,
        "macd_signal": 0.8,
        "volume_ratio": 1.1,
        "beta": 1.2,
        "drawdown_60d": -5.0,
        "volatility_20d": 20.0,
        "fwd_pe": 30.0,
        "target_price": 540.0,
    }
    row.update(overrides)
    return row


def test_connection_url_requires_ssl_and_rejects_bad_urls_without_echoing_them():
    assert "sslmode=require" in store._connection_url("postgresql://user:secret@host/db")
    url = "bad-user:private-password"
    with pytest.raises(store.StoreError) as exc:
        store.connect(url)
    assert "could not parse" in str(exc.value)
    assert url not in str(exc.value)
    assert "private-password" not in str(exc.value)


def test_ensure_table_creates_schema_and_enables_row_level_security():
    conn = FakeConnection()

    store.ensure_table(conn)

    sql = " ".join(query for query, _params in conn.executed).lower()
    assert "create table if not exists indicator_history" in sql
    assert "primary key (date, symbol)" in sql
    assert "enable row level security" in sql
    assert conn.commits == 1


def test_upsert_replaces_row_and_preserves_missing_business_snapshots():
    conn = FakeConnection()

    inserted = store.upsert_rows(conn, [_row(fwd_pe=None, target_price=None)])

    assert inserted == 1
    sql, values = conn.executed[0]
    assert "on conflict (date, symbol) do update" in sql.lower()
    assert "fwd_pe = coalesce(excluded.fwd_pe, indicator_history.fwd_pe)" in sql
    assert "target_price = coalesce(excluded.target_price, indicator_history.target_price)" in sql
    assert "close = excluded.close" in sql
    assert "sma200 = excluded.sma200" in sql
    assert values[0][-2:] == (None, None)
    assert conn.commits == 1


def test_prune_keeps_only_the_latest_rows_per_symbol_and_reports_the_count():
    class CountingCursor(FakeCursor):
        rowcount = 7

    class CountingConnection(FakeConnection):
        def cursor(self):
            return CountingCursor(self)

    conn = CountingConnection()

    removed = store.prune_old_rows(conn, keep=60)

    assert removed == 7
    sql, params = conn.executed[0]
    assert sql.lower().lstrip().startswith("delete from indicator_history")
    assert "partition by symbol order by date desc" in sql
    assert "ranked.row_number > %s" in sql
    assert params == (60,)
    assert conn.commits == 1


def test_prune_rejects_a_keep_value_that_would_delete_everything():
    with pytest.raises(store.StoreError):
        store.prune_old_rows(FakeConnection(), keep=0)


def test_prune_errors_are_wrapped_without_connection_details():
    class BrokenCursor(FakeCursor):
        def execute(self, _sql, _params=()):
            raise RuntimeError("postgres://user:password@db.example/private")

    class BrokenConnection(FakeConnection):
        def cursor(self):
            return BrokenCursor(self)

    with pytest.raises(store.StoreError) as exc:
        store.prune_old_rows(BrokenConnection())

    assert str(exc.value) == "could not prune indicator history"
    assert exc.value.__cause__ is None


def test_read_recent_limits_each_symbol_and_maps_rows_to_dicts():
    values = (
        date(2026, 12, 23), "MSFT", 500.0, 490.0, 450.0, 55.0, 1.2, 0.8,
        1.1, 1.2, -5.0, 20.0, 30.0, 540.0,
    )
    conn = FakeConnection([values])

    rows = store.read_recent(conn, ["msft"], days=12)

    assert rows == [{
        "date": date(2026, 12, 23), "symbol": "MSFT", "close": 500.0,
        "sma50": 490.0, "sma200": 450.0, "rsi14": 55.0, "macd": 1.2,
        "macd_signal": 0.8, "volume_ratio": 1.1, "beta": 1.2,
        "drawdown_60d": -5.0, "volatility_20d": 20.0, "fwd_pe": 30.0,
        "target_price": 540.0,
    }]
    sql, params = conn.executed[0]
    assert "row_number() over (partition by symbol order by date desc)" in sql
    assert params == (["MSFT"], 12)


def test_database_errors_are_wrapped_without_connection_details():
    class BrokenCursor(FakeCursor):
        def executemany(self, _sql, _values):
            raise RuntimeError("postgres://user:password@db.example/private")

    class BrokenConnection(FakeConnection):
        def cursor(self):
            return BrokenCursor(self)

    with pytest.raises(store.StoreError) as exc:
        store.upsert_rows(BrokenConnection(), [_row()])

    assert "could not write indicator history" == str(exc.value)
    assert "password" not in str(exc.value)
    assert "db.example" not in str(exc.value)


def test_connect_suppresses_original_exception_details(monkeypatch):
    import sys
    from types import SimpleNamespace

    def fail_connect(*_args, **_kwargs):
        raise RuntimeError("db-secret.internal:5432")

    monkeypatch.setitem(sys.modules, "psycopg", SimpleNamespace(connect=fail_connect))
    with pytest.raises(store.StoreError) as exc:
        store.connect("postgresql://user:secret@db-secret.internal/db")

    assert "could not connect" in str(exc.value)
    assert exc.value.__cause__ is None
    assert exc.value.__suppress_context__ is True


def test_list_symbols_returns_distinct_alphabetical_symbols():
    conn = FakeConnection([("SPY",), ("MSFT",), ("MSFT",), ("QQQ",)])

    symbols = store.list_symbols(conn)

    assert symbols == ["MSFT", "QQQ", "SPY"]
    sql, params = conn.executed[0]
    assert "select distinct symbol" in sql.lower()
    assert "order by symbol" in sql.lower()
    assert params == ()


def test_list_symbols_errors_are_safe():
    class BrokenCursor(FakeCursor):
        def execute(self, _sql, _params=()):
            raise RuntimeError("postgres://user:password@db.example/private")

    class BrokenConnection(FakeConnection):
        def cursor(self):
            return BrokenCursor(self)

    with pytest.raises(store.StoreError) as exc:
        store.list_symbols(BrokenConnection())

    assert str(exc.value) == "could not list indicator history symbols"
    assert exc.value.__cause__ is None

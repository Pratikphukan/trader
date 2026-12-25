import json
from datetime import date

import pandas as pd

from us_invest.cli import main
from us_invest.metrics import BusinessMetrics, PriceMetrics


def _write_portfolio(tmp_path):
    (tmp_path / "portfolio.yaml").write_text(
        "targets:\n  MSFT: 90\n  CASH: 10\nmonthly_budget_usd: 0\nsettings: {}\n"
    )
    (tmp_path / "holdings.json").write_text(json.dumps({
        "cash_usd": 100.0,
        "positions": {"MSFT": 1.0},
        "trades": [{"date": "2026-12-24"}],
    }))


def _frame(periods=230):
    dates = pd.bdate_range("2026-01-01", periods=periods)
    return pd.DataFrame({
        "Close": [100.0 + index * 0.2 for index in range(periods)],
        "Volume": [1000 + index for index in range(periods)],
    }, index=dates)


def test_history_sync_backfills_then_snapshots_latest_date(tmp_path, monkeypatch, capsys):
    import us_invest.cli as cli

    _write_portfolio(tmp_path)
    frame = _frame()
    metrics = {
        symbol: PriceMetrics(
            symbol,
            price=float(frame["Close"].iloc[-1]),
            as_of=frame.index[-1].date(),
            price_history=frame,
        )
        for symbol in ("MSFT", "SPY")
    }
    class Connection:
        def close(self):
            pass

    connection = Connection()
    upserted = []
    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://user:secret@host/db")
    monkeypatch.setattr(cli, "fetch_price_metrics", lambda symbols: metrics)
    monkeypatch.setattr(
        cli, "fetch_business_metrics",
        lambda symbols, path: ({"MSFT": BusinessMetrics("MSFT", forward_pe=30, analyst_target_price=550)}, None),
    )
    monkeypatch.setattr(cli.store, "connect", lambda url: connection)
    monkeypatch.setattr(cli.store, "ensure_table", lambda conn: None)
    monkeypatch.setattr(cli.store, "symbols_without_rows", lambda conn, symbols: {"MSFT"})
    calls = []
    monkeypatch.setattr(
        cli.store, "upsert_rows",
        lambda conn, rows: (calls.append("upsert"), upserted.extend(rows), len(rows))[-1],
    )
    monkeypatch.setattr(
        cli.store, "prune_old_rows",
        lambda conn, keep: (calls.append(("prune", keep)), 3)[-1],
    )

    result = main(["--dir", str(tmp_path), "history", "sync"])

    assert result == 0
    assert calls == ["upsert", ("prune", 60)]
    assert len(upserted) == 60
    assert upserted[0]["date"] == frame.index[-60].date()
    assert upserted[0]["fwd_pe"] is None and upserted[0]["target_price"] is None
    assert upserted[-1]["date"] == frame.index[-1].date()
    assert upserted[-1]["fwd_pe"] == 30
    assert upserted[-1]["target_price"] == 550
    output = capsys.readouterr().out
    assert "60 rows upserted" in output
    assert "3 old rows removed" in output


def test_history_sync_never_prunes_when_the_write_fails(tmp_path, monkeypatch, capsys):
    import us_invest.cli as cli

    _write_portfolio(tmp_path)
    frame = _frame()
    metrics = {
        symbol: PriceMetrics(
            symbol, price=float(frame["Close"].iloc[-1]), as_of=frame.index[-1].date(),
            price_history=frame,
        )
        for symbol in ("MSFT", "SPY")
    }

    class Connection:
        closed = False

        def close(self):
            self.closed = True

    connection = Connection()
    pruned = []

    def failing_upsert(conn, rows):
        raise cli.store.StoreError("could not write indicator history")

    monkeypatch.setenv("SUPABASE_DB_URL", "postgresql://user:secret@host/db")
    monkeypatch.setattr(cli, "fetch_price_metrics", lambda symbols: metrics)
    monkeypatch.setattr(cli, "fetch_business_metrics", lambda symbols, path: ({}, None))
    monkeypatch.setattr(cli.store, "connect", lambda url: connection)
    monkeypatch.setattr(cli.store, "ensure_table", lambda conn: None)
    monkeypatch.setattr(cli.store, "symbols_without_rows", lambda conn, symbols: set())
    monkeypatch.setattr(cli.store, "upsert_rows", failing_upsert)
    monkeypatch.setattr(cli.store, "prune_old_rows", lambda conn, keep: pruned.append(keep) or 0)

    result = main(["--dir", str(tmp_path), "history", "sync"])

    assert result == 2
    assert capsys.readouterr().err.strip() == "error: could not write indicator history"
    assert pruned == []
    assert connection.closed is True


def test_history_sync_skips_without_database_url(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)

    assert main(["--dir", str(tmp_path), "history", "sync"]) == 0
    assert "SUPABASE_DB_URL is not set" in capsys.readouterr().err


def test_email_dry_run_reads_but_never_writes_indicator_history(tmp_path, monkeypatch, capsys):
    import us_invest.cli as cli

    _write_portfolio(tmp_path)
    frame = _frame(40)
    metrics = {
        symbol: PriceMetrics(
            symbol, price=108.0, moving_average_200=None,
            as_of=frame.index[-1].date(), price_history=frame,
        )
        for symbol in ("MSFT", "SPY", "^VIX", "^TNX", "INR=X")
    }
    calls = []
    monkeypatch.setenv("SUPABASE_DB_URL", "test-database-url")
    monkeypatch.setattr(cli, "fetch_price_metrics", lambda symbols: metrics)
    monkeypatch.setattr(cli, "fetch_business_metrics", lambda symbols, path: ({}, None))
    monkeypatch.setattr(cli.store, "connect", lambda url: calls.append(("connect", url)) or object())
    monkeypatch.setattr(cli.store, "read_recent", lambda conn, symbols, days: calls.append(("read", days)) or [])
    monkeypatch.setattr(
        cli.store, "upsert_rows",
        lambda *_args: (_ for _ in ()).throw(AssertionError("email must not write history")),
    )

    result = main(["--dir", str(tmp_path), "email", "--dry-run"])
    captured = capsys.readouterr()

    assert result == 0
    assert calls == [("connect", "test-database-url"), ("read", 12)]
    assert "Indicator history status: available" in captured.out
    assert "Dry run: no email was sent." in captured.out


def test_missing_database_url_reports_not_configured_even_when_sync_was_skipped(monkeypatch):
    import us_invest.cli as cli

    monkeypatch.delenv("SUPABASE_DB_URL", raising=False)
    monkeypatch.setenv("INDICATOR_HISTORY_SYNC_RESULT", "skipped")

    rows, status = cli._read_indicator_history(["MSFT"])

    assert rows == []
    assert status == "not configured"


def test_configured_database_with_skipped_sync_reports_history_failure(monkeypatch):
    import us_invest.cli as cli

    monkeypatch.setenv("SUPABASE_DB_URL", "test-database-url")
    monkeypatch.setenv("INDICATOR_HISTORY_SYNC_RESULT", "skipped")
    monkeypatch.setattr(cli.store, "connect", lambda _url: object())
    monkeypatch.setattr(cli.store, "read_recent", lambda *_args, **_kwargs: [])

    rows, status = cli._read_indicator_history(["MSFT"])

    assert rows == []
    assert status == "history could not be saved"

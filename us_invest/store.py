"""Postgres storage for indicator history.

All database errors are converted to short messages that never include the
connection URL, host, or password.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TABLE = "indicator_history"
# Rolling window: the table keeps only the latest rows per symbol (about 60 trading days).
HISTORY_ROWS = 60
FIELDS = (
    "date",
    "symbol",
    "close",
    "sma50",
    "sma200",
    "rsi14",
    "macd",
    "macd_signal",
    "volume_ratio",
    "beta",
    "drawdown_60d",
    "volatility_20d",
    "fwd_pe",
    "target_price",
)


class StoreError(RuntimeError):
    """Safe, user-facing database error without connection details."""


def _connection_url(url: str) -> str:
    try:
        parsed = urlsplit(url.strip())
    except ValueError as exc:
        raise StoreError("could not parse the database URL") from exc
    if parsed.scheme not in {"postgres", "postgresql"} or not parsed.netloc:
        raise StoreError("could not parse the database URL")
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query.setdefault("sslmode", "require")
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), parsed.fragment))


def connect(url: str):
    if not url or not url.strip():
        raise StoreError("SUPABASE_DB_URL is not set")
    safe_url = _connection_url(url)
    try:
        import psycopg
    except ImportError as exc:
        raise StoreError("psycopg is not installed") from exc
    try:
        return psycopg.connect(safe_url, connect_timeout=10, prepare_threshold=None)
    except Exception as exc:
        raise StoreError("could not connect to indicator history database") from None


def ensure_table(conn: Any) -> None:
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """create table if not exists indicator_history (
                  date date not null,
                  symbol text not null,
                  close numeric,
                  sma50 numeric,
                  sma200 numeric,
                  rsi14 numeric,
                  macd numeric,
                  macd_signal numeric,
                  volume_ratio numeric,
                  beta numeric,
                  drawdown_60d numeric,
                  volatility_20d numeric,
                  fwd_pe numeric,
                  target_price numeric,
                  updated_at timestamptz not null default now(),
                  primary key (date, symbol)
                )"""
            )
            cursor.execute("alter table indicator_history enable row level security")
        conn.commit()
    except Exception as exc:
        raise StoreError("could not create indicator history table") from exc


def _rows_as_dicts(cursor: Any, rows: Iterable[Any]) -> list[dict[str, Any]]:
    names = [column.name if hasattr(column, "name") else column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in rows]


def read_recent(conn: Any, symbols: Iterable[str], days: int = 12) -> list[dict[str, Any]]:
    symbols = sorted({symbol.upper() for symbol in symbols})
    if not symbols or days <= 0:
        return []
    sql = """select date, symbol, close, sma50, sma200, rsi14, macd, macd_signal,
                     volume_ratio, beta, drawdown_60d, volatility_20d, fwd_pe, target_price
              from (
                select date, symbol, close, sma50, sma200, rsi14, macd, macd_signal,
                       volume_ratio, beta, drawdown_60d, volatility_20d, fwd_pe, target_price,
                       row_number() over (partition by symbol order by date desc) as row_number
                from indicator_history
                where symbol = any(%s)
              ) recent
              where row_number <= %s
              order by symbol, date desc"""
    try:
        with conn.cursor() as cursor:
            cursor.execute(sql, (symbols, days))
            rows = cursor.fetchall()
            return _rows_as_dicts(cursor, rows)
    except Exception as exc:
        raise StoreError("could not read indicator history") from exc


def list_symbols(conn: Any) -> list[str]:
    """Return the distinct symbols that have indicator history, alphabetically."""
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                f"select distinct symbol from {TABLE} "
                "where symbol is not null order by symbol"
            )
            symbols = {str(row[0]).strip().upper() for row in cursor.fetchall() if row and row[0]}
        return sorted(symbols)
    except Exception:
        raise StoreError("could not list indicator history symbols") from None


def symbols_without_rows(conn: Any, symbols: Iterable[str]) -> set[str]:
    requested = {symbol.upper() for symbol in symbols}
    if not requested:
        return set()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "select distinct symbol from indicator_history where symbol = any(%s)",
                (sorted(requested),),
            )
            present = {str(row[0]).upper() for row in cursor.fetchall()}
        return requested - present
    except Exception as exc:
        raise StoreError("could not check indicator history") from exc


def upsert_rows(conn: Any, rows: Iterable[Mapping[str, Any]]) -> int:
    values = [tuple(row.get(field) for field in FIELDS) for row in rows]
    if not values:
        return 0
    columns = ", ".join(FIELDS)
    placeholders = ", ".join(["%s"] * len(FIELDS))
    assignments = ", ".join(
        (
            f"{field} = coalesce(excluded.{field}, indicator_history.{field})"
            if field in {"fwd_pe", "target_price"}
            else f"{field} = excluded.{field}"
        )
        for field in FIELDS
        if field not in {"date", "symbol"}
    )
    sql = (
        f"insert into {TABLE} ({columns}) values ({placeholders}) "
        "on conflict (date, symbol) do update set "
        f"{assignments}, updated_at = now()"
    )
    try:
        with conn.cursor() as cursor:
            cursor.executemany(sql, values)
        conn.commit()
        return len(values)
    except Exception as exc:
        raise StoreError("could not write indicator history") from exc


def prune_old_rows(conn: Any, keep: int = HISTORY_ROWS) -> int:
    """Delete everything older than the latest `keep` rows of each symbol.

    Returns how many rows were removed. Call it only after a successful write, so a failed
    run never shrinks the history.
    """
    if keep < 1:
        raise StoreError("keep must be at least 1")
    sql = f"""delete from {TABLE} as history
              using (
                select symbol, date,
                       row_number() over (partition by symbol order by date desc) as row_number
                from {TABLE}
              ) ranked
              where history.symbol = ranked.symbol
                and history.date = ranked.date
                and ranked.row_number > %s"""
    try:
        with conn.cursor() as cursor:
            cursor.execute(sql, (keep,))
            removed = max(int(getattr(cursor, "rowcount", 0) or 0), 0)
        conn.commit()
        return removed
    except Exception:
        raise StoreError("could not prune indicator history") from None

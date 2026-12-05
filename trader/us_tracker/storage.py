"""SQLite persistence for US catalog metadata and daily price snapshots."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from trader.us_tracker.models import CatalogEntry, DailyBar


class TrackerStore:
    def __init__(self, path: Path | str = "data/us_tracker/tracker.sqlite3") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def _initialize(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS catalog (
                    symbol TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    exchange TEXT,
                    asset_type TEXT,
                    source TEXT NOT NULL,
                    refreshed_at TEXT NOT NULL,
                    groww_membership TEXT NOT NULL DEFAULT 'unknown',
                    active INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS snapshots (
                    session_date TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    currency TEXT NOT NULL DEFAULT 'USD',
                    volume REAL,
                    vwap REAL,
                    daily_change_pct REAL,
                    source_timestamp TEXT,
                    retrieved_at TEXT NOT NULL,
                    source TEXT NOT NULL,
                    status TEXT NOT NULL,
                    PRIMARY KEY (session_date, symbol)
                );
                CREATE INDEX IF NOT EXISTS snapshots_symbol_date
                    ON snapshots(symbol, session_date DESC);
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )

    def replace_catalog(self, entries: Iterable[CatalogEntry]) -> int:
        rows = list(entries)
        if not rows:
            raise ValueError("Refusing to replace the catalog with an empty provider response.")
        refreshed_at = max(entry.refreshed_at for entry in rows).isoformat()
        with self._connect() as conn:
            with conn:
                conn.execute("UPDATE catalog SET active = 0")
                conn.executemany(
                    """INSERT INTO catalog
                       (symbol, name, exchange, asset_type, source, refreshed_at,
                        groww_membership, active)
                       VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                       ON CONFLICT(symbol) DO UPDATE SET
                         name=excluded.name, exchange=excluded.exchange,
                         asset_type=excluded.asset_type, source=excluded.source,
                         refreshed_at=excluded.refreshed_at,
                         groww_membership=excluded.groww_membership, active=1""",
                    [
                        (
                            entry.symbol,
                            entry.name,
                            entry.exchange,
                            entry.asset_type,
                            entry.source,
                            entry.refreshed_at.isoformat(),
                            entry.groww_membership,
                        )
                        for entry in rows
                    ],
                )
                conn.execute(
                    "INSERT INTO metadata(key, value) VALUES('catalog_refreshed_at', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (refreshed_at,),
                )
                conn.execute(
                    "INSERT INTO metadata(key, value) VALUES('catalog_source', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (rows[0].source,),
                )
        return len(rows)

    def active_catalog(self) -> list[dict[str, object]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT symbol, name, exchange, asset_type, source, refreshed_at, "
                "groww_membership FROM catalog WHERE active=1 ORDER BY symbol"
            ).fetchall()
        return [dict(row) for row in rows]

    def save_snapshot(self, session_date: date, bars: Iterable[DailyBar]) -> dict[str, int]:
        """Persist bars and explicit missing rows for every active catalog symbol."""
        bar_by_symbol = {bar.symbol: bar for bar in bars}
        if not bar_by_symbol:
            raise ValueError("Refusing to save an empty market response as a successful snapshot.")

        with self._connect() as conn:
            catalog_rows = conn.execute(
                "SELECT symbol FROM catalog WHERE active=1 ORDER BY symbol"
            ).fetchall()
            if not catalog_rows:
                raise ValueError("The symbol catalog is empty; refresh the catalog first.")
            prior_rows = conn.execute(
                """SELECT symbol, close FROM (
                       SELECT symbol, close,
                              ROW_NUMBER() OVER (
                                  PARTITION BY symbol ORDER BY session_date DESC
                              ) AS row_num
                       FROM snapshots
                       WHERE session_date < ? AND status='available'
                   ) WHERE row_num=1""",
                (session_date.isoformat(),),
            ).fetchall()
            prior_close = {row["symbol"]: row["close"] for row in prior_rows}

            now = datetime.now(timezone.utc).isoformat()
            payload = []
            available_count = 0
            for row in catalog_rows:
                symbol = row["symbol"]
                bar = bar_by_symbol.get(symbol)
                if bar and bar.close is not None:
                    previous = prior_close.get(symbol)
                    change = (
                        (bar.close / previous - 1) * 100
                        if previous is not None and previous > 0
                        else None
                    )
                    available_count += 1
                    payload.append(
                        (
                            session_date.isoformat(), symbol, bar.open, bar.high, bar.low,
                            bar.close, bar.currency, bar.volume, bar.vwap, change,
                            bar.source_timestamp.isoformat() if bar.source_timestamp else None,
                            bar.retrieved_at.isoformat(), bar.source, "available",
                        )
                    )
                else:
                    payload.append(
                        (
                            session_date.isoformat(), symbol, None, None, None, None,
                            "USD", None, None, None, None, now,
                            "Massive grouped US stocks daily bars", "unavailable",
                        )
                    )

            with conn:
                conn.executemany(
                    """INSERT INTO snapshots
                       (session_date, symbol, open, high, low, close, currency, volume, vwap,
                        daily_change_pct, source_timestamp, retrieved_at, source, status)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(session_date, symbol) DO UPDATE SET
                         open=excluded.open, high=excluded.high, low=excluded.low,
                         close=excluded.close, currency=excluded.currency,
                         volume=excluded.volume, vwap=excluded.vwap,
                         daily_change_pct=excluded.daily_change_pct,
                         source_timestamp=excluded.source_timestamp,
                         retrieved_at=excluded.retrieved_at, source=excluded.source,
                         status=excluded.status""",
                    payload,
                )
                conn.execute(
                    "INSERT INTO metadata(key, value) VALUES('latest_session_date', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (session_date.isoformat(),),
                )
                newest = conn.execute(
                    "SELECT MAX(session_date) AS d FROM snapshots"
                ).fetchone()["d"]
                cutoff = date.fromisoformat(newest) - timedelta(days=180)
                conn.execute(
                    "DELETE FROM snapshots WHERE session_date < ?",
                    (cutoff.isoformat(),),
                )
        return {
            "catalog_count": len(catalog_rows),
            "available_count": available_count,
            "unavailable_count": len(catalog_rows) - available_count,
        }

    def latest_snapshot(self, query: str = "", sort_by: str = "symbol", descending: bool = False) -> list[dict[str, object]]:
        allowed_sort = {
            "symbol", "name", "exchange", "asset_type", "close",
            "daily_change_pct", "volume", "status",
        }
        if sort_by not in allowed_sort:
            raise ValueError(f"Unsupported sort field: {sort_by}")
        sort_column = {
            "symbol": "c.symbol",
            "name": "c.name",
            "exchange": "c.exchange",
            "asset_type": "c.asset_type",
            "close": "s.close",
            "daily_change_pct": "s.daily_change_pct",
            "volume": "s.volume",
            "status": "s.status",
        }[sort_by]
        with self._connect() as conn:
            latest = conn.execute(
                "SELECT MAX(session_date) AS session_date FROM snapshots"
            ).fetchone()["session_date"]
            if latest is None:
                return []
            sql = (
                "SELECT c.symbol, c.name, c.exchange, c.asset_type, "
                "c.groww_membership, s.session_date, s.open, s.high, s.low, s.close, "
                "s.currency, s.volume, s.vwap, s.daily_change_pct, s.source_timestamp, "
                "s.retrieved_at, s.source, s.status "
                "FROM catalog c LEFT JOIN snapshots s "
                "ON s.symbol=c.symbol AND s.session_date=? "
                "WHERE c.active=1"
            )
            params: list[object] = [latest]
            if query:
                sql += " AND (c.symbol LIKE ? OR c.name LIKE ?)"
                params.extend((f"%{query}%", f"%{query}%"))
            direction = "DESC" if descending else "ASC"
            sql += (
                f" ORDER BY CASE WHEN {sort_column} IS NULL THEN 1 ELSE 0 END, "
                f"{sort_column} {direction}, c.symbol"
            )
            rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def latest_session_date(self) -> str | None:
        with self._connect() as conn:
            row = conn.execute("SELECT MAX(session_date) AS d FROM snapshots").fetchone()
        return row["d"]


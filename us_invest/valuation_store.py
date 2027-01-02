"""Storage for independently dated trailing and forward P/E observations."""
from pathlib import Path
from typing import Any

from us_invest.financial_data import FinancialError

SQL_PATH = Path(__file__).parent / "sql" / "us_valuation_snapshots.sql"


def ensure_table(conn: Any) -> None:
    try:
        with conn.cursor() as cursor:
            cursor.execute(SQL_PATH.read_text(encoding="utf-8"))
        conn.commit()
    except Exception:
        conn.rollback()
        raise FinancialError("Could not create the valuation table.") from None


def save_snapshot(conn: Any, symbol: str, observed_on, forward_pe, trailing_pe=None) -> None:
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                insert into us_valuation_snapshots
                  (symbol, observed_on, forward_pe, trailing_pe, trailing_observed_on, source)
                values (%s, %s, %s, %s, %s, 'Yahoo Finance via yfinance')
                on conflict (symbol) do update set
                  forward_pe = case when excluded.forward_pe is not null
                    and excluded.observed_on >= us_valuation_snapshots.observed_on
                    then excluded.forward_pe else us_valuation_snapshots.forward_pe end,
                  observed_on = case when excluded.forward_pe is not null
                    and excluded.observed_on >= us_valuation_snapshots.observed_on
                    then excluded.observed_on else us_valuation_snapshots.observed_on end,
                  trailing_pe = case when excluded.trailing_pe is not null
                    and (us_valuation_snapshots.trailing_observed_on is null
                      or excluded.trailing_observed_on >= us_valuation_snapshots.trailing_observed_on)
                    then excluded.trailing_pe else us_valuation_snapshots.trailing_pe end,
                  trailing_observed_on = case when excluded.trailing_pe is not null
                    and (us_valuation_snapshots.trailing_observed_on is null
                      or excluded.trailing_observed_on >= us_valuation_snapshots.trailing_observed_on)
                    then excluded.trailing_observed_on else us_valuation_snapshots.trailing_observed_on end,
                  source = excluded.source, collected_at = now()
            """, (symbol, observed_on, forward_pe, trailing_pe, observed_on if trailing_pe is not None else None))
        conn.commit()
    except Exception:
        conn.rollback()
        raise FinancialError("Could not save the valuation snapshot.") from None


def read_snapshots(conn: Any, symbols: list[str]) -> dict[str, dict]:
    if not symbols:
        return {}
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                select symbol, observed_on, forward_pe, trailing_pe, trailing_observed_on
                from us_valuation_snapshots where symbol = any(%s)
            """, (symbols,))
            return {symbol: {"observed_on": day, "forward_pe": forward,
                             "trailing_pe": trailing, "trailing_observed_on": trailing_day}
                    for symbol, day, forward, trailing, trailing_day in cursor.fetchall()}
    except Exception as exc:
        # A missing table or columns means the new collector has not run yet.
        if getattr(exc, "sqlstate", None) == "42P01":
            conn.rollback()
            return {}
        if getattr(exc, "sqlstate", None) == "42703":
            conn.rollback()
            try:
                with conn.cursor() as cursor:
                    cursor.execute("""
                        select symbol, observed_on, forward_pe from us_valuation_snapshots
                        where symbol = any(%s)
                    """, (symbols,))
                    return {symbol: {"observed_on": day, "forward_pe": pe}
                            for symbol, day, pe in cursor.fetchall()}
            except Exception:
                raise FinancialError("Could not read valuation snapshots.") from None
        raise FinancialError("Could not read valuation snapshots.") from None

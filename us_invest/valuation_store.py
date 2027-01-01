"""Storage for observed forward P/E snapshots."""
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


def save_snapshot(conn: Any, symbol: str, observed_on, forward_pe) -> None:
    try:
        with conn.cursor() as cursor:
            cursor.execute("""
                insert into us_valuation_snapshots (symbol, observed_on, forward_pe, source)
                values (%s, %s, %s, 'Yahoo Finance via yfinance')
                on conflict (symbol) do update set
                  forward_pe = case when excluded.observed_on = us_valuation_snapshots.observed_on
                    then coalesce(excluded.forward_pe, us_valuation_snapshots.forward_pe)
                    else excluded.forward_pe end,
                  observed_on = excluded.observed_on, source = excluded.source, collected_at = now()
                where excluded.observed_on >= us_valuation_snapshots.observed_on
            """, (symbol, observed_on, forward_pe))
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
                select symbol, observed_on, forward_pe from us_valuation_snapshots
                where symbol = any(%s)
            """, (symbols,))
            result = {}
            for symbol, day, pe in cursor.fetchall():
                result[symbol] = {"observed_on": day, "forward_pe": pe}
            return result
    except Exception as exc:
        if getattr(exc, "sqlstate", None) == "42P01":
            return {}
        raise FinancialError("Could not read valuation snapshots.") from None

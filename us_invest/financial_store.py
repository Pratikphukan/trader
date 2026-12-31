"""Storage for annual financials. Errors never expose connection details."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from us_invest.financial_data import AnnualFinancials, Company, FIELDS, UNIVERSE_VERSION, FinancialError

SQL_PATH = Path(__file__).parent / "sql" / "us_company_financials.sql"
TABLE = "us_company_financials"


def ensure_table(conn: Any) -> None:
    try:
        with conn.cursor() as cursor:
            cursor.execute(SQL_PATH.read_text(encoding="utf-8"))
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise FinancialError("Could not create the financials table.") from None


def upsert_annual(conn: Any, company: Company, years: Sequence[AnnualFinancials]) -> int:
    """Insert new periods; only replace existing values with complete, nonolder facts."""
    from psycopg.types.json import Jsonb

    columns = ", ".join(FIELDS)
    placeholders = ", ".join(["%s"] * len(FIELDS))
    health_fields = ("net_income", "operating_cash_flow", "capex")
    updates = ", ".join(f"{field} = excluded.{field}" for field in health_fields)
    # Revenue is optional for health and must not erase a newer stored value.
    revenue_newer = (
        "excluded.revenue is not null and "
        f"coalesce(excluded.provenance->'revenue'->>'filed', '') >= "
        f"coalesce({TABLE}.provenance->'revenue'->>'filed', '')"
    )
    # A newer, explicitly invalid capex fact must replace a superseded value.
    complete = (
        "excluded.net_income is not null and excluded.operating_cash_flow is not null "
        "and (excluded.capex is not null or excluded.provenance->'capex'->>'issue' = 'negative capex')"
    )
    newer = " and ".join(
        f"coalesce(excluded.provenance->'{field}'->>'filed', '') >= "
        f"coalesce({TABLE}.provenance->'{field}'->>'filed', '')"
        for field in health_fields
    )
    sql = f"""
        insert into {TABLE}
          (cik, fiscal_start, fiscal_end, symbol, company_name, sector, currency,
           {columns}, provenance, universe_version)
        values (%s, %s, %s, %s, %s, %s, %s, {placeholders}, %s, %s)
        on conflict (cik, fiscal_end) do update set
          fiscal_start = excluded.fiscal_start, symbol = excluded.symbol,
          company_name = excluded.company_name, sector = excluded.sector,
          currency = excluded.currency, {updates},
          revenue = case when {revenue_newer} then excluded.revenue else {TABLE}.revenue end,
          provenance = jsonb_strip_nulls(excluded.provenance || jsonb_build_object(
            'revenue', case when {revenue_newer} then excluded.provenance->'revenue'
                            else {TABLE}.provenance->'revenue' end
          )),
          universe_version = excluded.universe_version, collected_at = now()
        where {complete} and {newer}
    """
    written = 0
    try:
        with conn.cursor() as cursor:
            for year in years:
                cursor.execute(sql, (
                    company.cik, year.fiscal_start, year.fiscal_end, company.symbol,
                    company.name, company.sector, year.currency,
                    *(getattr(year, field) for field in FIELDS),
                    Jsonb(year.provenance), UNIVERSE_VERSION,
                ))
                written += cursor.rowcount
        conn.commit()
        return written
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise FinancialError("Could not save annual financials.") from None


def read_company(conn: Any, cik: str) -> list[dict]:
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                f"""select fiscal_start, fiscal_end, currency, revenue, net_income,
                    operating_cash_flow, capex, provenance, universe_version, collected_at
                    from {TABLE} where cik = %s order by fiscal_end desc limit 5""",
                (cik,),
            )
            names = [col.name if hasattr(col, "name") else col[0] for col in cursor.description]
            return [dict(zip(names, row)) for row in cursor.fetchall()]
    except Exception as exc:
        if getattr(exc, "sqlstate", None) == "42P01":
            return []
        raise FinancialError("Could not read annual financials.") from None

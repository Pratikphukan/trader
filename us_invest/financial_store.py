"""Storage for annual financials. Errors never expose connection details."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from us_invest.financial_data import (
    AnnualFinancials, Company, FIELDS, UNIVERSE_VERSION, FinancialError, financial_profile,
)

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
    provenance_base = "excluded.provenance"
    if company.sector.casefold() == "financials" and financial_profile(company.industry) in {"bank", "insurance"}:
        # Banks and insurers may not report industrial cash flow or capex tags.
        updates = "net_income = excluded.net_income"
        complete = "excluded.net_income is not null"
        newer = (f"coalesce(excluded.provenance->'net_income'->>'filed', '') >= "
                 f"coalesce({TABLE}.provenance->'net_income'->>'filed', '')")
        provenance_base = (f"{TABLE}.provenance || "
                           "jsonb_build_object('net_income', excluded.provenance->'net_income')")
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
          provenance = jsonb_strip_nulls({provenance_base} || jsonb_build_object(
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
                changed = cursor.rowcount > 0
                if year.sector_metrics and company.sector.casefold() == "financials":
                    # Merge each metric by filing date independently of cash flow completeness.
                    newer_metric = """coalesce(e.value->>'filed', '') >=
                        coalesce(t.sector_metrics->e.key->>'filed', '')
                        and t.sector_metrics->e.key is distinct from e.value"""
                    cursor.execute(f"""
                        update {TABLE} as t set sector_metrics = t.sector_metrics || (
                            select coalesce(jsonb_object_agg(e.key, e.value), '{{}}'::jsonb)
                            from jsonb_each(%s::jsonb) as e where {newer_metric}
                        )
                        where t.cik = %s and t.fiscal_end = %s and exists (
                            select 1 from jsonb_each(%s::jsonb) as e where {newer_metric}
                        )
                    """, (Jsonb(year.sector_metrics), company.cik, year.fiscal_end, Jsonb(year.sector_metrics)))
                    changed = changed or cursor.rowcount > 0
                written += int(changed)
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
                    operating_cash_flow, capex, provenance, universe_version, collected_at,
                    coalesce(to_jsonb(t)->'sector_metrics', '{{}}'::jsonb) as sector_metrics
                    from {TABLE} as t where cik = %s order by fiscal_end desc limit 5""",
                (cik,),
            )
            names = [col.name if hasattr(col, "name") else col[0] for col in cursor.description]
            return [dict(zip(names, row)) for row in cursor.fetchall()]
    except Exception as exc:
        if getattr(exc, "sqlstate", None) == "42P01":
            return []
        raise FinancialError("Could not read annual financials.") from None


def read_screen_rows(conn: Any, ciks: Sequence[str]) -> dict[str, list[dict]]:
    """Read at most five annual rows per issuer in one query."""
    if not ciks:
        return {}
    try:
        with conn.cursor() as cursor:
            cursor.execute(f"""
                select cik, fiscal_end, net_income, operating_cash_flow, capex,
                       coalesce(to_jsonb(r)->'sector_metrics', '{{}}'::jsonb) as sector_metrics
                from (
                    select t.*, row_number() over (partition by cik order by fiscal_end desc) as rn
                    from {TABLE} as t where cik = any(%s)
                ) as r
                where rn <= 5 order by cik, fiscal_end desc
            """, (list(dict.fromkeys(ciks)),))
            names = [col.name if hasattr(col, "name") else col[0] for col in cursor.description]
            grouped: dict[str, list[dict]] = {}
            for row in cursor.fetchall():
                item = dict(zip(names, row))
                grouped.setdefault(item.pop("cik"), []).append(item)
            return grouped
    except Exception as exc:
        if getattr(exc, "sqlstate", None) == "42P01":
            return {}
        raise FinancialError("Could not read the financial health shortlist.") from None

"""Manually collect SEC annual financials for one fixed batch."""
from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv

from us_invest import financial_store, store
from us_invest.financial_data import (
    BATCH_SIZE, UNIVERSE_VERSION, FinancialError, SecClient, assess_health,
    has_annual_filing_facts, load_universe, parse_company_facts, select_batch,
)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--batch", help="Inclusive range, for example 1-50")
    choice.add_argument("--list-batches", action="store_true", help="List available ranges")
    parser.add_argument("--preview", action="store_true", help="Print selected tickers without collecting")
    args = parser.parse_args(argv)
    load_dotenv()
    try:
        universe = load_universe()
        if args.list_batches:
            for start in range(1, len(universe) + 1, BATCH_SIZE):
                print(f"{start}-{start + BATCH_SIZE - 1} ({min(BATCH_SIZE, len(universe) - start + 1)} stocks)")
            return 0
        companies = select_batch(universe, args.batch)
        print(f"Universe: {UNIVERSE_VERSION}; batch: {args.batch}; stocks: {len(companies)}")
        if args.preview:
            print(", ".join(company.symbol for company in companies))
            return 0
        client = SecClient(os.getenv("SEC_USER_AGENT", "").strip())
        url = os.getenv("SUPABASE_DB_URL", "").strip()
        if not url:
            raise FinancialError("SUPABASE_DB_URL is not set.")
        conn = store.connect(url)
        failed = 0
        unknown = 0
        canonical = {}
        for company in universe:
            canonical.setdefault(company.cik, company)
        processed = {}
        try:
            financial_store.ensure_table(conn)
            for company in companies:
                if company.cik in processed:
                    print(f"{company.symbol}: skipped shared CIK already processed as {processed[company.cik]}")
                    continue
                try:
                    payload = client.company_facts(company.cik)
                    years = parse_company_facts(payload)
                    if not years:
                        if not has_annual_filing_facts(payload):
                            unknown += 1
                            processed[company.cik] = company.symbol
                            print(f"{company.symbol}: Unknown — no 10-K/10-K/A filing facts available")
                            continue
                        raise FinancialError("No supported annual USD facts found.")
                    # Use a stable name and symbol even when a share class is in another batch.
                    written = financial_store.upsert_annual(conn, canonical[company.cik], years)
                    processed[company.cik] = company.symbol
                    print(f"{company.symbol}: {len(years)} periods, {written} written, {len(years) - written} unchanged")
                except FinancialError as exc:
                    failed += 1
                    print(f"{company.symbol}: {exc}", file=sys.stderr)
        finally:
            conn.close()
        if unknown:
            print(f"{unknown} issuers have no annual filing facts (Unknown); existing records were preserved.")
        if failed:
            print(f"{failed} companies failed; successful writes were preserved.", file=sys.stderr)
            return 1
        return 0
    except (FinancialError, store.StoreError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

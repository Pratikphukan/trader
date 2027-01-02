"""Manually collect forward P/E snapshots for one universe batch."""
from __future__ import annotations

import argparse
import os
import sys
import time
from datetime import datetime, timezone

from dotenv import load_dotenv

from us_invest import store, valuation_store
from us_invest.financial_data import BATCH_SIZE, FinancialError, load_universe, select_batch
from us_invest.valuation import finite_pe


def fetch_forward_pe(symbol: str, *, ticker_factory=None, sleep=time.sleep):
    if ticker_factory is None:
        import yfinance as yf
        ticker_factory = yf.Ticker
    yahoo_symbol = symbol.replace(".", "-")
    for attempt in range(3):
        try:
            info = ticker_factory(yahoo_symbol).get_info()
            if not isinstance(info, dict) or not info:
                raise ValueError("empty response")
            return finite_pe(info.get("forwardPE"))
        except Exception:
            if attempt == 2:
                raise FinancialError("Yahoo Finance request failed.") from None
            sleep(2 ** (attempt + 1))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True, help="Inclusive range, e.g. 1-50")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args(argv)
    load_dotenv()
    try:
        companies = select_batch(load_universe(), args.batch)
        print(f"Batch {args.batch}: {len(companies)} securities")
        if args.preview:
            print(", ".join(c.symbol for c in companies))
            return 0
        url = os.getenv("SUPABASE_DB_URL", "").strip()
        if not url:
            raise FinancialError("SUPABASE_DB_URL is not set.")
        day = datetime.now(timezone.utc).date()
        conn = store.connect(url)
        failed = missing = 0
        try:
            valuation_store.ensure_table(conn)
            for company in companies:
                try:
                    pe = fetch_forward_pe(company.symbol)
                    valuation_store.save_snapshot(conn, company.symbol, day, pe)
                    missing += int(pe is None)
                    print(f"{company.symbol}: {'P/E unavailable' if pe is None else 'saved'}")
                except FinancialError as exc:
                    failed += 1
                    print(f"{company.symbol}: {exc}", file=sys.stderr)
                time.sleep(1)
        finally:
            conn.close()
        print(f"Valuation collection complete: {missing} unavailable, {failed} failed.")
        return 1 if failed else 0
    except (FinancialError, store.StoreError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

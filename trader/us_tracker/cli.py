"""Command line for catalog refresh, daily snapshots, search, and CSV export."""

from __future__ import annotations

import argparse
import csv
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from trader.us_tracker.providers.massive import MassiveProvider
from trader.us_tracker.sheets import authorize_sheets, publish_latest
from trader.us_tracker.storage import TrackerStore


def _last_completed_session(provider: MassiveProvider) -> tuple[date, list]:
    # Massive's free EOD feed exposes the previous session after midnight ET.
    candidate = datetime.now(ZoneInfo("America/New_York")).date() - timedelta(days=1)
    for _ in range(10):
        bars = provider.fetch_daily_bars(candidate)
        if bars:
            return candidate, bars
        candidate -= timedelta(days=1)
    raise RuntimeError("No grouped EOD bars were returned for the last 10 calendar days.")


def _refresh(args: argparse.Namespace) -> int:
    store = TrackerStore(os.getenv("US_STOCKS_DB", "data/us_tracker/tracker.sqlite3"))
    provider = MassiveProvider()
    if not args.skip_catalog or not store.active_catalog():
        catalog = provider.fetch_catalog()
        catalog_count = store.replace_catalog(catalog)
    else:
        catalog_count = len(store.active_catalog())

    if args.date:
        session_date = date.fromisoformat(args.date)
        bars = provider.fetch_daily_bars(session_date)
        if not bars:
            raise RuntimeError(f"No EOD bars were returned for {session_date}.")
    else:
        session_date, bars = _last_completed_session(provider)

    coverage = store.save_snapshot(session_date, bars)
    rows = store.latest_snapshot()
    summary = {**coverage, "catalog_count": catalog_count, "session_date": session_date.isoformat()}
    if args.sheets:
        publish_latest(rows, summary=summary)

    print(f"Session: {session_date.isoformat()}")
    print(f"US-market catalog: {catalog_count} symbols (Groww membership unverified)")
    print(
        f"Quotes: {coverage['available_count']}/{coverage['catalog_count']} available; "
        f"{coverage['unavailable_count']} missing"
    )
    if args.sheets:
        print("Google Sheets: Latest Snapshot updated")
    return 0


def _export(args: argparse.Namespace) -> int:
    store = TrackerStore(os.getenv("US_STOCKS_DB", "data/us_tracker/tracker.sqlite3"))
    rows = store.latest_snapshot(query=args.query, sort_by=args.sort_by, descending=args.descending)
    if not rows:
        raise RuntimeError("No snapshot exists yet. Run the refresh command first.")
    output = Path(args.csv)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} rows to {output}")
    return 0


def _search(args: argparse.Namespace) -> int:
    store = TrackerStore(os.getenv("US_STOCKS_DB", "data/us_tracker/tracker.sqlite3"))
    rows = store.latest_snapshot(
        query=args.query, sort_by=args.sort_by, descending=args.descending
    )[: args.limit]
    if not rows:
        print("No matching symbols. Refresh the tracker first or adjust the search.")
        return 0
    fields = ("symbol", "name", "exchange", "asset_type", "close", "daily_change_pct", "status")
    print("\t".join(fields))
    for row in rows:
        print("\t".join("" if row.get(field) is None else str(row.get(field)) for field in fields))
    print(f"Showing {len(rows)} row(s); Groww membership is unverified.")
    return 0


def _authorize_sheets(_: argparse.Namespace) -> int:
    authorize_sheets()
    print("Google Sheets OAuth token saved to data/us_tracker/token.json")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="us-stocks", description="Read-only US market snapshot tracker")
    subparsers = parser.add_subparsers(dest="command", required=True)

    refresh = subparsers.add_parser("refresh", help="Refresh US symbols and the latest EOD snapshot")
    refresh.add_argument("--skip-catalog", action="store_true", help="Reuse the last saved catalog instead of refreshing it")
    refresh.add_argument("--date", help="Explicit session date in YYYY-MM-DD format")
    refresh.add_argument("--sheets", action="store_true", help="Replace the configured Google Sheets snapshot tab")
    refresh.set_defaults(handler=_refresh)

    export = subparsers.add_parser("export", help="Export the latest snapshot to CSV")
    export.add_argument("--csv", default="data/us_tracker/latest.csv", help="Output CSV path")
    export.add_argument("--query", default="", help="Filter by symbol or company name")
    export.add_argument("--sort-by", default="symbol", help="Sort field: symbol, name, exchange, asset_type, close, daily_change_pct, volume, status")
    export.add_argument("--descending", action="store_true")
    export.set_defaults(handler=_export)

    search = subparsers.add_parser("search", help="Search the latest snapshot")
    search.add_argument("query", nargs="?", default="")
    search.add_argument("--sort-by", default="symbol", help="symbol, name, exchange, asset_type, close, daily_change_pct, volume, status")
    search.add_argument("--descending", action="store_true")
    search.add_argument("--limit", type=int, default=50)
    search.set_defaults(handler=_search)

    authorize = subparsers.add_parser(
        "authorize-sheets", help="Authorize this computer to create a Sheets OAuth token"
    )
    authorize.set_defaults(handler=_authorize_sheets)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


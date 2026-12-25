"""Commands:

    python -m us_invest init                      create your config and holdings files
    python -m us_invest status                    show your mix against the target
    python -m us_invest plan [--budget 50]        say what to buy this month
    python -m us_invest deposit 100               you added dollars on Groww
    python -m us_invest record SPY 35 --price 739.7 --fee 1
                                                  you bought $35 of SPY on Groww
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import replace
from pathlib import Path

from us_invest import storage
from us_invest.plan import CASH, Plan, make_plan, portfolio_rows
from us_invest.prices import fetch_quotes
from us_invest.metrics import PriceMetrics, fetch_business_metrics, fetch_price_metrics
from us_invest.indicators import backfill_rows, indicators_for_history
from us_invest.mailer import MailerError, send_report
from us_invest.report import build_report, render_html, render_text
from us_invest import sheet, store

EXAMPLES = Path(__file__).parent / "examples"


def _paths(args: argparse.Namespace) -> tuple[Path, Path]:
    base = Path(args.dir)
    return base / "portfolio.yaml", base / "holdings.json"


def _symbols(targets: dict[str, float], data: dict) -> list[str]:
    return sorted((set(targets) | set(data["positions"])) - {CASH})


def _business_cache_path(args: argparse.Namespace) -> Path:
    return Path(
        getattr(args, "cache_path", None)
        or os.getenv("US_INVEST_CACHE_PATH", str(Path(args.dir) / "cache" / "business_metrics.json"))
    )


def _indicator_values(all_metrics: dict, symbols: list[str], business: dict) -> dict:
    spy = all_metrics.get("SPY")
    spy_frame = spy.price_history if spy else None
    results = {}
    for symbol in symbols:
        metric = all_metrics.get(symbol)
        if metric is None or metric.price_history is None or metric.as_of is None:
            continue
        business_metric = business.get(symbol)
        results[symbol] = indicators_for_history(
            metric.price_history,
            spy_frame,
            metric.as_of,
            symbol=symbol,
            fwd_pe=business_metric.forward_pe if business_metric else None,
            target_price=business_metric.analyst_target_price if business_metric else None,
        )
    return {symbol: value for symbol, value in results.items() if value is not None}


def _read_indicator_history(symbols: list[str]) -> tuple[list[dict], str]:
    url = os.getenv("SUPABASE_DB_URL", "").strip()
    sync_result = os.getenv("INDICATOR_HISTORY_SYNC_RESULT", "").strip().lower()
    if not url:
        return [], "not configured"
    connection = None
    try:
        connection = store.connect(url)
        rows = store.read_recent(connection, symbols, days=12)
        if sync_result in {"failure", "skipped", "cancelled"}:
            return rows, "history could not be saved"
        return rows, "available"
    except store.StoreError:
        return [], "history could not be saved"
    finally:
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass


def _history_sync(args: argparse.Namespace) -> int:
    url = os.getenv("SUPABASE_DB_URL", "").strip()
    if not url:
        print("Indicator history sync skipped: SUPABASE_DB_URL is not set.", file=sys.stderr)
        return 0

    sheet_id = os.getenv("GOOGLE_SHEET_ID", "").strip()
    if sheet_id:
        client = sheet.build_google_client()
        targets, _monthly_budget, _settings, holdings = sheet.read_inputs(client, sheet_id)
    else:
        config, holdings_path = _paths(args)
        targets, _monthly_budget, _settings = storage.load_config(config)
        holdings = storage.load_holdings(holdings_path)

    symbols = _symbols(targets, holdings)
    if not symbols:
        print("Indicator history sync skipped: no tracked symbols.", file=sys.stderr)
        return 0
    fetched = fetch_price_metrics(sorted(set(symbols) | {"SPY"}))
    business, _fetched_at = fetch_business_metrics(symbols, _business_cache_path(args))
    spy_metric = fetched.get("SPY")
    spy_frame = spy_metric.price_history if spy_metric else None
    connection = store.connect(url)
    try:
        store.ensure_table(connection)
        new_symbols = store.symbols_without_rows(connection, symbols)
        rows = []
        for symbol in symbols:
            metric = fetched.get(symbol)
            if metric is None or metric.price_history is None or metric.as_of is None:
                continue
            business_metric = business.get(symbol)
            forward_pe = business_metric.forward_pe if business_metric else None
            target_price = business_metric.analyst_target_price if business_metric else None
            if symbol in new_symbols:
                backfill = backfill_rows(
                    metric.price_history, spy_frame, symbol=symbol, days=store.HISTORY_ROWS
                )
                if backfill:
                    backfill[-1] = replace(
                        backfill[-1], fwd_pe=forward_pe, target_price=target_price
                    )
                rows.extend(item.as_record() for item in backfill)
            else:
                current = indicators_for_history(
                    metric.price_history,
                    spy_frame,
                    metric.as_of,
                    symbol=symbol,
                    fwd_pe=forward_pe,
                    target_price=target_price,
                )
                if current is not None:
                    rows.append(current.as_record())
        written = store.upsert_rows(connection, rows)
        # Only after a successful write: keep the latest 60 rows per symbol, drop the rest.
        removed = store.prune_old_rows(connection, keep=store.HISTORY_ROWS)
    finally:
        connection.close()
    print(
        f"Indicator history sync complete: {written} rows upserted, "
        f"{removed} old rows removed."
    )
    return 0


def _print_rows(plan: Plan) -> None:
    print(f"{'Holding':<8}{'Value $':>10}{'Now %':>8}{'Target %':>10}{'Gap $':>10}")
    for r in plan.rows:
        print(
            f"{r.symbol:<8}{r.value_usd:>10,.2f}{r.current_pct:>8.1f}"
            f"{r.target_pct:>10.1f}{r.gap_usd:>10,.2f}"
        )
    print(f"{'Total':<8}{plan.total_usd:>10,.2f}")


def _init(args: argparse.Namespace) -> int:
    config, holdings = _paths(args)
    config.parent.mkdir(parents=True, exist_ok=True)
    for target, name in ((config, "portfolio.yaml"), (holdings, "holdings.json")):
        if target.exists():
            print(f"kept existing {target}")
        else:
            target.write_text((EXAMPLES / name).read_text())
            print(f"created {target}")
    print("Edit both files, then run: python -m us_invest plan")
    return 0


def _status(args: argparse.Namespace) -> int:
    config, holdings = _paths(args)
    targets, _, settings = storage.load_config(config)
    data = storage.load_holdings(holdings)
    quotes = fetch_quotes(_symbols(targets, data))
    total, rows = portfolio_rows(targets, data["positions"], data["cash_usd"], quotes)
    _print_rows(Plan(total_usd=total, budget_usd=0, rows=rows))
    return 0


def _plan(args: argparse.Namespace) -> int:
    config, holdings = _paths(args)
    targets, default_budget, settings = storage.load_config(config)
    data = storage.load_holdings(holdings)
    budget = args.budget if args.budget is not None else default_budget
    quotes = fetch_quotes(_symbols(targets, data))
    plan = make_plan(targets, data["positions"], data["cash_usd"], quotes, budget, settings)

    _print_rows(plan)
    print(f"\nCash ${data['cash_usd']:,.2f}; budget this month ${plan.budget_usd:,.2f}\n")
    if plan.orders:
        print("Suggested orders (place them yourself on Groww, use a LIMIT order near the price):")
        for o in plan.orders:
            week = quotes[o.symbol].week_change_pct
            week_text = "" if week is None else f", {week:+.1f}% over about a week"
            print(
                f"  BUY {o.symbol}: ${o.amount_usd:,.2f} (about {o.shares:.4f} shares at "
                f"${o.price:,.2f}{week_text})\n"
                f"       brokerage about ${o.fee_usd:,.2f} ({o.fee_pct:.1f}%), "
                f"total ${o.total_usd:,.2f}"
            )
        print(f"\nTotal spend ${plan.spend_usd:,.2f}; cash left ${data['cash_usd'] - plan.spend_usd:,.2f}")
        print("After you buy, run: python -m us_invest record SYMBOL AMOUNT --price P --fee F")
    for note in plan.notes:
        print(f"note: {note}")
    print("\nThis is a rule-based plan, not a prediction or financial advice.")
    return 0


def _daily_report(args: argparse.Namespace) -> int:
    html_out = getattr(args, "html_out", None)
    if html_out and not getattr(args, "dry_run", False):
        raise ValueError("--html-out requires --dry-run.")

    sender = os.getenv("GMAIL_ADDRESS", "")
    app_password = os.getenv("GMAIL_APP_PASSWORD", "")
    recipient = os.getenv("EMAIL_TO", "")
    if args.command == "email" and not args.dry_run and not all((sender, app_password, recipient)):
        raise MailerError("Set GMAIL_ADDRESS, GMAIL_APP_PASSWORD, and EMAIL_TO.")

    sheet_id = os.getenv("GOOGLE_SHEET_ID", "").strip()
    client = None
    history: list[dict] = []
    previous_flags = []
    history_available = False
    has_previous_run = False
    if sheet_id:
        client = sheet.build_google_client()
        targets, monthly_budget, settings, holdings = sheet.read_inputs(client, sheet_id)
        history, previous_flags, history_available, has_previous_run = sheet.read_report_history(client, sheet_id)
        print("Source: Google Sheet.", file=sys.stderr)
    else:
        config, holdings_path = _paths(args)
        targets, monthly_budget, settings = storage.load_config(config)
        holdings = storage.load_holdings(holdings_path)
        print("Source: local files.", file=sys.stderr)
    symbols = _symbols(targets, holdings)
    all_metrics = fetch_price_metrics(sorted(set(symbols) | {"SPY", "^VIX", "^TNX", "INR=X"}))
    prices = {symbol: all_metrics.get(symbol) for symbol in symbols}
    if not any(metric is not None and metric.price is not None for metric in prices.values()):
        raise RuntimeError("No portfolio price data was available; Yahoo Finance may be unavailable.")
    vix_metric = all_metrics.get("^VIX")
    vix = vix_metric.price if vix_metric else None
    ten_year_metric = all_metrics.get("^TNX")
    inr_metric = all_metrics.get("INR=X")

    business, fetched_at = fetch_business_metrics(symbols, _business_cache_path(args))
    indicator_values = _indicator_values(all_metrics, symbols, business)
    indicator_history, indicator_history_status = _read_indicator_history(symbols)
    report = build_report(
        targets,
        holdings,
        monthly_budget,
        settings,
        prices,
        business,
        vix,
        business_fetched_at=fetched_at,
        history=history,
        previous_flags=previous_flags,
        has_previous_run=has_previous_run,
        history_available=history_available,
        inr_metrics=inr_metric,
        vix_metrics=vix_metric,
        ten_year_metrics=ten_year_metric,
        indicator_values=indicator_values,
        indicator_history=indicator_history,
        indicator_history_status=indicator_history_status,
    )
    if args.command == "check" or args.dry_run:
        print(render_text(report))
    if args.command == "email" and not args.dry_run:
        send_report(report, sender, app_password, recipient)
        if client is not None:
            sheet.write_report_history(
                client,
                sheet_id,
                report.report_date,
                business,
                report.flags,
                report.data_quality,
            )
        print("Email sent.")
    elif args.command == "email":
        print("Dry run: no email was sent.")
        if html_out:
            output_path = Path(html_out)
            output_path.write_text(render_html(report), encoding="utf-8")
            print(f"HTML preview written to {output_path}.")
    return 0


def _deposit(args: argparse.Namespace) -> int:
    _, holdings = _paths(args)
    data = storage.load_holdings(holdings)
    storage.record_deposit(data, args.amount)
    storage.save_holdings(holdings, data)
    print(f"Cash is now ${data['cash_usd']:,.2f}")
    return 0


def _record(args: argparse.Namespace) -> int:
    _, holdings = _paths(args)
    data = storage.load_holdings(holdings)
    storage.record_buy(data, args.symbol, args.amount, args.price, args.fee)
    storage.save_holdings(holdings, data)
    sym = args.symbol.upper()
    print(f"Recorded. {sym}: {data['positions'][sym]:.4f} shares; cash ${data['cash_usd']:,.2f}")
    return 0


def _sheet_init(args: argparse.Namespace) -> int:
    sheet_id = os.getenv("GOOGLE_SHEET_ID", "").strip()
    if not sheet_id:
        raise RuntimeError("Set GOOGLE_SHEET_ID before running `python -m us_invest sheet init`.")
    config_path, holdings_path = _paths(args)
    client = sheet.build_google_client()
    sheet.init_sheet(client, sheet_id, config_path, holdings_path, force=args.force)
    print("Initialized Google Sheet tabs from local portfolio files.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="us_invest", description="Monthly US investing helper")
    parser.add_argument("--dir", default=str(storage.DEFAULT_DIR), help="Folder with your files")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="Create config and holdings files").set_defaults(handler=_init)
    sub.add_parser("status", help="Show current mix").set_defaults(handler=_status)

    plan = sub.add_parser("plan", help="Suggest this month's buys")
    plan.add_argument("--budget", type=float, help="USD to invest this month")
    plan.set_defaults(handler=_plan)

    deposit = sub.add_parser("deposit", help="Record dollars added on Groww")
    deposit.add_argument("amount", type=float)
    deposit.set_defaults(handler=_deposit)

    record = sub.add_parser("record", help="Record a buy you made on Groww")
    record.add_argument("symbol")
    record.add_argument("amount", type=float, help="Order amount in USD, without fees")
    record.add_argument("--price", type=float, required=True, help="Average price per share")
    record.add_argument("--fee", type=float, default=0.0, help="Brokerage and charges in USD")
    record.set_defaults(handler=_record)

    check = sub.add_parser("check", help="Build the daily portfolio report")
    check.add_argument("--cache-path", help="Business-metric cache file")
    check.set_defaults(handler=_daily_report)

    email = sub.add_parser("email", help="Email the daily portfolio report")
    email.add_argument("--dry-run", action="store_true", help="Print the report without sending")
    email.add_argument("--cache-path", help="Business-metric cache file")
    email.add_argument(
        "--html-out",
        metavar="FILE",
        help="Write an HTML preview file; requires --dry-run",
    )
    email.set_defaults(handler=_daily_report)

    history = sub.add_parser("history", help="Manage indicator history")
    history_sub = history.add_subparsers(dest="history_command", required=True)
    history_sync = history_sub.add_parser(
        "sync", help="Insert or replace indicator history rows in Supabase"
    )
    history_sync.add_argument("--cache-path", help="Business-metric cache file")
    history_sync.set_defaults(handler=_history_sync)

    sheet_parser = sub.add_parser("sheet", help="Manage the Google Sheets portfolio")
    sheet_sub = sheet_parser.add_subparsers(dest="sheet_command", required=True)
    sheet_init = sheet_sub.add_parser("init", help="Create or seed the six portfolio tabs")
    sheet_init.add_argument("--force", action="store_true", help="Overwrite existing tab data")
    sheet_init.set_defaults(handler=_sheet_init)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except (OSError, RuntimeError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

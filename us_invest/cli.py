"""Commands:

    python -m us_invest init                      create your config and holdings files
    python -m us_invest status                    show your mix against the target
    python -m us_invest plan [--budget 50]        say what to buy this month
    python -m us_invest deposit 100               you added dollars on Groww
    python -m us_invest record SPY 35 --price 739.7 --fee 1
                                                  you bought $35 of SPY on Groww
    python -m us_invest watchlist [--dry-run]     rank S&P 500 by liquidity and momentum
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from us_invest import storage
from us_invest.plan import CASH, Plan, make_plan, portfolio_rows
from us_invest.prices import fetch_quotes
from us_invest.metrics import PriceMetrics, fetch_business_metrics, fetch_price_metrics
from us_invest.mailer import MailerError, send_report
from us_invest.report import build_report, render_text
from us_invest import sheet, watchlist

EXAMPLES = Path(__file__).parent / "examples"


def _paths(args: argparse.Namespace) -> tuple[Path, Path]:
    base = Path(args.dir)
    return base / "portfolio.yaml", base / "holdings.json"


def _symbols(targets: dict[str, float], data: dict) -> list[str]:
    return sorted((set(targets) | set(data["positions"])) - {CASH})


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
    all_metrics = fetch_price_metrics([*symbols, "^VIX", "INR=X"])
    prices = {symbol: all_metrics.get(symbol) for symbol in symbols}
    if not any(metric is not None and metric.price is not None for metric in prices.values()):
        raise RuntimeError("No portfolio price data was available; Yahoo Finance may be unavailable.")
    vix_metric = all_metrics.get("^VIX")
    vix = vix_metric.price if vix_metric else None
    inr_metric = all_metrics.get("INR=X")

    cache_path = Path(
        args.cache_path
        or os.getenv("US_INVEST_CACHE_PATH", str(Path(args.dir) / "cache" / "business_metrics.json"))
    )
    business, fetched_at = fetch_business_metrics(symbols, cache_path)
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


def _watchlist(args: argparse.Namespace) -> int:
    from datetime import date

    symbols, used_fallback = watchlist.fetch_universe(args.universe)
    frames = watchlist.download_prices(symbols)
    scores = [
        score for symbol in symbols
        if (score := watchlist.score_symbol(symbol, frames.get(symbol), args.lookback_days)) is not None
    ]

    sheet_id = os.getenv("GOOGLE_SHEET_ID", "").strip()
    client = sheet.build_google_client() if sheet_id else None
    budget: float | None = None
    try:  # the budget only adds a note; a missing config must not stop the ranking
        if client is not None:
            budget = sheet.read_inputs(client, sheet_id)[1]
        else:
            config, _ = _paths(args)
            budget = storage.load_config(config)[1]
    except (OSError, ValueError, KeyError, RuntimeError):
        print("note: monthly budget not available; skipping the budget note.", file=sys.stderr)

    rows = watchlist.rank_symbols(scores, args.min_traded_value_musd, budget)
    print(watchlist.render_table(
        rows, args.top, used_fallback=used_fallback, scored=len(scores), total=len(symbols),
    ))
    if args.dry_run:
        return 0

    csv_path = Path(args.dir) / "watchlist.csv"
    watchlist.write_csv(csv_path, rows)
    print(f"\nFull ranked list saved to {csv_path}")
    if client is not None:
        meta = [
            ["run_date", date.today().isoformat()],
            ["universe", args.universe + (" (fallback list)" if used_fallback else "")],
            ["lookback_days", args.lookback_days],
            ["min_traded_value_musd", args.min_traded_value_musd],
            ["scored", f"{len(scores)} / {len(symbols)}"],
        ]
        sheet.write_watchlist(client, sheet_id, meta, watchlist.TABLE_HEADER, watchlist.table_rows(rows))
        print("Watchlist tab updated in Google Sheets.")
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
    email.set_defaults(handler=_daily_report)

    wl = sub.add_parser("watchlist", help="Rank a US stock universe by liquidity and momentum")
    wl.add_argument("--universe", choices=["sp500", "nasdaq100"], default="sp500")
    wl.add_argument("--top", type=int, default=10, help="How many ranked stocks to print")
    wl.add_argument("--lookback-days", type=int, default=90)
    wl.add_argument("--min-traded-value-musd", type=float, default=100.0,
                    help="Minimum average daily traded value in USD millions")
    wl.add_argument("--dry-run", action="store_true", help="Print only; write no CSV or sheet")
    wl.set_defaults(handler=_watchlist)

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

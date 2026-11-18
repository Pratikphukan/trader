"""Compare every strategy side-by-side on the same data.

Pulls historical data once, then runs all strategies against it and prints
a leaderboard sorted by P&L. Saves a per-stock breakdown too.

Usage:
    python -m scripts.compare_strategies --days 365
    python -m scripts.compare_strategies --days 60 --interval 15m
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import config.settings  # noqa: F401 — loads .env
import pandas as pd
from config.settings import SETTINGS
from trader.backtest import run_backtest
from trader.data.historical import GrowwHistoricalProvider, SyntheticHistoricalProvider
from trader.strategies import list_strategies

log = logging.getLogger(__name__)


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare all strategies on the same data.")
    parser.add_argument("--symbols", default=",".join(SETTINGS.watchlist))
    parser.add_argument("--days", type=int, default=180)
    parser.add_argument("--interval", default=SETTINGS.candle_interval,
                        help="Candle interval (e.g. 1d, 15m, 5m). Default from settings.")
    parser.add_argument("--cash", type=float, default=25_000.0)
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--strategies", default=",".join(list_strategies()),
                        help="Comma-separated. Default: all.")
    parser.add_argument("--no-regime", action="store_true",
                        help="Disable the market-regime filter for this run.")
    parser.add_argument("--ab-regime", action="store_true",
                        help="Run each strategy twice — with and without the regime filter — for direct comparison.")
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    strategies = [s.strip() for s in args.strategies.split(",") if s.strip()]

    # Fetch history once and reuse across all strategy runs.
    print(f"Fetching {args.days}d of {args.interval} candles for {len(symbols)} symbols...")
    provider = SyntheticHistoricalProvider() if args.synthetic else GrowwHistoricalProvider()
    history: dict[str, pd.DataFrame] = {}
    for s in symbols:
        df = provider.get_candles(s, interval=args.interval, days=args.days)
        if df.empty:
            print(f"  skip {s}: no data")
            continue
        history[s] = df
        print(f"  {s}: {len(df)} bars [{df.index[0].date()} → {df.index[-1].date()}]")
    if not history:
        print("No data fetched. Bailing.")
        return 1

    # Fetch market index once for the regime filter (skipped if --no-regime).
    # Pull extra bars BEFORE the test window so the detector is warm on day 1.
    index_history = None
    if not args.no_regime:
        idx_sym = SETTINGS.regime.index_symbol
        warmup_extra = int((SETTINGS.regime.slow_window + SETTINGS.regime.slope_lookback) * 1.6)
        print(f"  index {idx_sym}: ", end="")
        index_history = provider.get_candles(idx_sym, interval=args.interval,
                                              days=args.days + warmup_extra)
        if index_history.empty:
            print("no data — regime filter will be disabled")
            index_history = None
        else:
            print(f"{len(index_history)} bars (incl. {warmup_extra}d pre-warmup)")

    print(f"\nRunning {len(strategies)} strategies on {len(history)} symbols...\n")
    results = []
    for name in strategies:
        runs: list[tuple[str, bool]] = []
        if args.ab_regime:
            runs = [(name, False), (name, True)]
        else:
            runs = [(name, not args.no_regime)]
        for label_name, use_filter in runs:
            try:
                r = run_backtest(
                    strategy_name=label_name,
                    symbols=list(history.keys()),
                    days=args.days,
                    starting_cash=args.cash,
                    history=history,
                    index_history=index_history,
                    use_regime_filter=use_filter,
                    write_csv=False,
                )
                if args.ab_regime:
                    r["strategy"] = f"{label_name}{'+regime' if use_filter else '-regime'}"
                results.append(r)
            except Exception as e:
                print(f"  {label_name:12s} FAILED: {e}")

    if not results:
        return 1

    df = pd.DataFrame(results)
    cols = ["strategy", "pnl_inr", "pnl_pct", "trades", "closed_round_trips",
            "win_rate_pct", "sharpe_annualized", "max_drawdown_pct", "final_equity"]
    if "regime_blocked_buys" in df.columns:
        cols.append("regime_blocked_buys")
    df = df[cols].sort_values("pnl_inr", ascending=False).reset_index(drop=True)

    print("\n=== Leaderboard ===")
    print(df.to_string(index=False))

    # Buy-and-hold is our benchmark — flag strategies that lose to it.
    hold_row = df[df["strategy"] == "hold"]
    if not hold_row.empty:
        bench = float(hold_row.iloc[0]["pnl_inr"])
        print(f"\nBenchmark (buy-and-hold): ₹{bench:+.2f}")
        beaten = df[(df["strategy"] != "hold") & (df["pnl_inr"] > bench)]
        if beaten.empty:
            print("No strategy beat buy-and-hold. Do not deploy any of these as-is.")
        else:
            print(f"Beating benchmark: {', '.join(beaten['strategy'].tolist())}")

    out_path = SETTINGS.logs_dir / "leaderboard.csv"
    df.to_csv(out_path, index=False)
    print(f"\nSaved to {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

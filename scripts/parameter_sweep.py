"""Grid-search a single strategy's parameters on the same historical window.

Cautionary note printed at the end: parameter sweeps are how people invent
overfit strategies that look great in backtest and bleed in production. Treat
the "best" cell as a starting point for walk-forward testing, not a final answer.

Usage examples:
    python -m scripts.parameter_sweep --strategy sma
    python -m scripts.parameter_sweep --strategy bollinger --days 365
    python -m scripts.parameter_sweep --strategy donchian --interval 15m --days 60
"""
from __future__ import annotations

import argparse
import itertools
import logging
import sys

import config.settings  # noqa: F401
import pandas as pd
from config.settings import SETTINGS
from trader.backtest import run_backtest
from trader.data.historical import GrowwHistoricalProvider, SyntheticHistoricalProvider
from trader.strategies import STRATEGY_REGISTRY

# Parameter grids — kept small (≤ ~30 combinations each) so a sweep finishes
# quickly. Add more dimensions only if you're prepared to deal with the
# combinatorial blow-up.
GRIDS: dict[str, dict[str, list]] = {
    "sma": {
        "fast": [5, 10, 20, 30],
        "slow": [40, 50, 100, 200],
    },
    "rsi": {
        "period": [7, 14, 21],
        "oversold": [20.0, 25.0, 30.0, 35.0],
    },
    "donchian": {
        "entry_window": [10, 20, 55],
        "exit_window": [5, 10, 20],
    },
    "bollinger": {
        "window": [10, 20, 30],
        "num_std": [1.5, 2.0, 2.5],
        "stop_pct": [0.03, 0.05],
    },
    "momentum": {
        "lookback": [20, 60, 120],
        "top_n": [1, 2, 3],
        "rebalance_every": [5, 10, 20],
    },
}


def main() -> int:
    parser = argparse.ArgumentParser(description="Grid-search a strategy's parameters.")
    parser.add_argument("--strategy", choices=list(GRIDS), required=True)
    parser.add_argument("--symbols", default=",".join(SETTINGS.watchlist))
    parser.add_argument("--days", type=int, default=180)
    parser.add_argument("--interval", default=SETTINGS.candle_interval)
    parser.add_argument("--cash", type=float, default=25_000.0)
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--rank-by", default="pnl_inr",
                        choices=["pnl_inr", "sharpe_annualized", "win_rate_pct"])
    args = parser.parse_args()

    logging.basicConfig(level=logging.ERROR, format="%(levelname)s %(message)s")

    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    print(f"Fetching {args.days}d of {args.interval} candles for {len(symbols)} symbols...")
    provider = SyntheticHistoricalProvider() if args.synthetic else GrowwHistoricalProvider()
    history = {}
    for s in symbols:
        df = provider.get_candles(s, interval=args.interval, days=args.days)
        if not df.empty:
            history[s] = df
    if not history:
        print("No data.")
        return 1

    grid = GRIDS[args.strategy]
    keys = list(grid.keys())
    combos = list(itertools.product(*(grid[k] for k in keys)))

    # Drop nonsensical combos (e.g. SMA fast >= slow).
    def is_valid(params: dict) -> bool:
        if args.strategy == "sma":
            return params["fast"] < params["slow"]
        if args.strategy == "donchian":
            return params["entry_window"] >= params["exit_window"]
        return True

    cls = STRATEGY_REGISTRY[args.strategy]
    rows = []
    print(f"Sweeping {len(combos)} combinations of {keys}...")
    for combo in combos:
        params = dict(zip(keys, combo))
        if not is_valid(params):
            continue
        try:
            strat = cls(**params)
        except Exception as e:
            print(f"  skip {params}: {e}")
            continue
        result = run_backtest(
            strategy_name=args.strategy,
            symbols=list(history.keys()),
            days=args.days,
            starting_cash=args.cash,
            history=history,
            strategy=strat,
            write_csv=False,
        )
        rows.append({**params, **{k: result[k] for k in
                                  ("pnl_inr", "pnl_pct", "trades", "win_rate_pct",
                                   "sharpe_annualized", "max_drawdown_pct")}})

    if not rows:
        print("All combinations failed.")
        return 1

    df = pd.DataFrame(rows).sort_values(args.rank_by, ascending=False).reset_index(drop=True)
    print(f"\n=== Top 10 by {args.rank_by} ===")
    print(df.head(10).to_string(index=False))
    print("\n=== Worst 5 ===")
    print(df.tail(5).to_string(index=False))

    out_path = SETTINGS.logs_dir / f"sweep_{args.strategy}.csv"
    df.to_csv(out_path, index=False)
    print(f"\nFull results saved to {out_path}")
    print()
    print("⚠ CAUTION: The 'best' row was picked AFTER seeing the data. This is")
    print("  overfitting. To trust it, split your data: tune on the first 70%,")
    print("  then re-verify on the last 30%. Drop in performance is normal.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

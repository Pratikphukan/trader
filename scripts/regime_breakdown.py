"""Visualize what the regime detector saw, day by day.

Use this BEFORE tuning the filter. It shows:
  - % of bars in each regime over the window
  - Every regime transition with date and index price
  - Optional matplotlib chart (index price with regime-colored background)

If you're seeing 0-trade strategies and wondering whether the filter is too
strict, this tells you the truth: were there actually any BULL bars to trade in?

Usage:
    python -m scripts.regime_breakdown --days 365
    python -m scripts.regime_breakdown --days 180 --interval 1d --plot
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

import config.settings  # noqa: F401 — loads .env
from config.settings import SETTINGS
from trader.data.historical import GrowwHistoricalProvider, SyntheticHistoricalProvider
from trader.regime import MarketRegime, RegimeDetector


def main() -> int:
    parser = argparse.ArgumentParser(description="Show how the market was classified by the regime detector.")
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--interval", default=SETTINGS.candle_interval)
    parser.add_argument("--index", default=SETTINGS.regime.index_symbol)
    parser.add_argument("--fast", type=int, default=SETTINGS.regime.fast_window)
    parser.add_argument("--slow", type=int, default=SETTINGS.regime.slow_window)
    parser.add_argument("--slope-lookback", type=int, default=SETTINGS.regime.slope_lookback)
    parser.add_argument("--synthetic", action="store_true")
    parser.add_argument("--plot", action="store_true", help="Save a PNG chart of price + regime overlay.")
    parser.add_argument("--show-transitions", action="store_true", default=True)
    args = parser.parse_args()

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    provider = SyntheticHistoricalProvider() if args.synthetic else GrowwHistoricalProvider()
    print(f"Fetching {args.days}d of {args.interval} candles for index {args.index}...")
    df = provider.get_candles(args.index, interval=args.interval, days=args.days)
    if df.empty:
        print(f"No data for {args.index}. Try a different symbol or --synthetic.")
        return 1
    print(f"  got {len(df)} bars [{df.index[0].date()} → {df.index[-1].date()}]\n")

    detector = RegimeDetector(
        fast_window=args.fast, slow_window=args.slow, slope_lookback=args.slope_lookback,
    )
    labels = detector.classify_series(df)

    print(f"Detector config: fast={args.fast}, slow={args.slow}, slope_lookback={args.slope_lookback}")
    print(f"BULL  = close > {args.slow}d SMA AND {args.slow}d SMA rising")
    print(f"BEAR  = close < {args.slow}d SMA AND {args.slow}d SMA falling")
    print(f"SIDEWAYS = neither of the above")
    print(f"UNKNOWN  = not enough data yet (first ~{detector.warmup_bars()} bars)\n")

    counts = labels.value_counts()
    total = len(labels)
    print("=== Regime breakdown ===")
    for regime in [MarketRegime.BULL, MarketRegime.SIDEWAYS, MarketRegime.BEAR, MarketRegime.UNKNOWN]:
        n = int(counts.get(regime, 0))
        pct = n / total * 100 if total else 0.0
        bar = "█" * int(pct / 2)
        print(f"  {regime.value:9s} {n:4d} bars  {pct:5.1f}%  {bar}")

    # Index return over the window for context.
    start_px, end_px = float(df["close"].iloc[0]), float(df["close"].iloc[-1])
    print(f"\n{args.index} return over window: {start_px:.2f} → {end_px:.2f} "
          f"({(end_px/start_px - 1) * 100:+.2f}%)")

    if args.show_transitions:
        print("\n=== Regime transitions ===")
        transitions = []
        prev = labels.iloc[0]
        run_start = labels.index[0]
        for ts, label in labels.items():
            if label != prev:
                transitions.append((run_start, ts, prev))
                run_start = ts
                prev = label
        transitions.append((run_start, labels.index[-1], prev))
        for start, end, regime in transitions:
            duration = (end - start).days
            start_px_t = float(df.loc[start, "close"])
            end_px_t = float(df.loc[end, "close"])
            ret_pct = (end_px_t / start_px_t - 1) * 100
            print(f"  {regime.value:9s}  {start.date()} → {end.date()}  "
                  f"({duration:3d}d)  {start_px_t:7.2f} → {end_px_t:7.2f}  ({ret_pct:+5.1f}%)")

    if args.plot:
        try:
            import matplotlib.pyplot as plt
        except ImportError:
            print("\nmatplotlib not available — skipping chart.")
            return 0
        fig, ax = plt.subplots(figsize=(13, 5))
        ax.plot(df.index, df["close"], color="black", linewidth=1.0, label=args.index)
        slow_sma = df["close"].rolling(args.slow).mean()
        ax.plot(df.index, slow_sma, color="blue", linewidth=0.8, alpha=0.7, label=f"{args.slow}d SMA")
        colors = {MarketRegime.BULL: "#c8e6c9", MarketRegime.BEAR: "#ffcdd2",
                  MarketRegime.SIDEWAYS: "#fff9c4", MarketRegime.UNKNOWN: "#eeeeee"}
        for regime, color in colors.items():
            mask = labels == regime
            if mask.any():
                ax.fill_between(df.index, df["close"].min(), df["close"].max(),
                                where=mask, color=color, alpha=0.4, step="post")
        ax.set_title(f"{args.index} with regime classification — {args.days}d")
        ax.legend(loc="upper left")
        out = SETTINGS.logs_dir / f"regime_{args.index}_{args.days}d.png"
        plt.tight_layout()
        plt.savefig(out, dpi=120)
        print(f"\nChart saved → {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

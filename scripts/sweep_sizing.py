"""One-off: is the problem the cost drag, or the strategy edge itself?

Compares each strategy with the regime filter ON vs OFF at baseline sizing,
reporting GROSS P&L (zero-fee) vs NET, trip count and win rate. If gross is
negative, sizing/fees aren't the issue — the edge is.
"""
from __future__ import annotations

import logging

from config.settings import SETTINGS
from trader.backtest import run_backtest
from trader.data.historical import GrowwHistoricalProvider

logging.basicConfig(level=logging.WARNING, format="%(levelname)-7s %(message)s")

DAYS = 180
STRATEGIES = ["sma", "rsi", "donchian", "bollinger", "momentum"]

provider = GrowwHistoricalProvider()
symbols = list(SETTINGS.watchlist)
print(f"Fetching {len(symbols)} symbols x {DAYS}d ...")
history = {s: provider.get_candles(s, interval=SETTINGS.candle_interval, days=DAYS) for s in symbols}
history = {s: df for s, df in history.items() if not df.empty}

warm = int((SETTINGS.regime.slow_window + SETTINGS.regime.slope_lookback) * 1.6)
index_history = provider.get_candles(SETTINGS.regime.index_symbol,
                                     interval=SETTINGS.candle_interval, days=DAYS + warm)

hdr = f"{'strategy':10s} {'regime':7s} {'net P&L':>9s} {'gross':>8s} {'charges':>8s} {'trips':>6s} {'win%':>6s}"
print("\n" + hdr)
print("-" * len(hdr))
for strat in STRATEGIES:
    for regime in (True, False):
        r = run_backtest(
            strat, symbols, days=DAYS,
            history={s: df.copy() for s, df in history.items()},
            index_history=index_history.copy(),
            write_csv=False,
            use_regime_filter=regime,
            max_daily_loss_inr=100_000,
        )
        print(f"{strat:10s} {'ON' if regime else 'OFF':7s} {r['pnl_inr']:>9.0f} "
              f"{r['gross_pnl_inr']:>8.0f} {r['total_charges_inr']:>8.0f} "
              f"{r['closed_round_trips']:>6d} {r['win_rate_pct']:>6.1f}")
    print()

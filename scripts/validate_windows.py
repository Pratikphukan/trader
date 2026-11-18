"""Walk-forward validation: is a strategy's edge real or just one lucky window?

Fetches a long history once, then replays each strategy across several rolling
windows. A robust edge is positive across MOST windows; a fluke is positive in
one and negative in the rest. We report net P&L per window for regime ON and OFF.
"""
from __future__ import annotations

import logging
import statistics

from config.settings import SETTINGS
from trader.backtest import run_backtest
from trader.data.historical import GrowwHistoricalProvider

logging.basicConfig(level=logging.WARNING, format="%(levelname)-7s %(message)s")

import os

INTERVAL = os.getenv("BT_INTERVAL", "15m")   # "1d" or "15m"
FETCH_DAYS = int(os.getenv("BT_DAYS", "85")) # 15m retention ~3 months
WINDOW_BARS = int(os.getenv("BT_WIN", "325"))   # ~13 trading days of 15m bars
STEP_BARS = int(os.getenv("BT_STEP", "160"))    # slide ~half a window
STRATEGIES = ["sma", "rsi", "donchian", "bollinger", "momentum"]

provider = GrowwHistoricalProvider()
symbols = list(SETTINGS.watchlist)
print(f"Fetching {len(symbols)} symbols x {FETCH_DAYS}d @ {INTERVAL} ...")
history = {s: provider.get_candles(s, interval=INTERVAL, days=FETCH_DAYS) for s in symbols}
history = {s: df for s, df in history.items() if not df.empty}

index_history = provider.get_candles(SETTINGS.regime.index_symbol,
                                     interval=INTERVAL, days=FETCH_DAYS)

# Trading calendar = the index's bar dates (continuous, used to cut windows).
calendar = list(index_history.index)
windows = []
i = 0
while i + WINDOW_BARS < len(calendar):
    windows.append((calendar[i], calendar[i + WINDOW_BARS]))
    i += STEP_BARS
print(f"{len(windows)} windows of ~{WINDOW_BARS} bars (step {STEP_BARS}).\n")


def run(strat, start, end, regime):
    sliced = {s: df.loc[start:end] for s, df in history.items()}
    sliced = {s: df for s, df in sliced.items() if len(df) > 5}
    if not sliced:
        return None
    r = run_backtest(
        strat, list(sliced), days=WINDOW_BARS,
        history={s: df.copy() for s, df in sliced.items()},
        index_history=index_history.loc[:end].copy(),  # full prefix => warm detector
        write_csv=False, use_regime_filter=regime,
        max_daily_loss_inr=100_000,
    )
    return r["pnl_inr"], r["closed_round_trips"]


for regime in (True, False):
    print(f"=== Regime filter {'ON' if regime else 'OFF'} — net P&L per window ===")
    head = f"{'strategy':10s}" + "".join(f"{f'w{n+1}':>8s}" for n in range(len(windows))) + f"{'mean':>9s}{'+ve':>6s}"
    print(head)
    print("-" * len(head))
    for strat in STRATEGIES:
        cells, pnls = [], []
        for (start, end) in windows:
            res = run(strat, start, end, regime)
            pnl = 0.0 if res is None else res[0]
            pnls.append(pnl)
            cells.append(f"{pnl:>8.0f}")
        pos = sum(1 for p in pnls if p > 0)
        mean = statistics.mean(pnls) if pnls else 0.0
        print(f"{strat:10s}" + "".join(cells) + f"{mean:>9.0f}{pos:>3d}/{len(pnls)}")
    print()

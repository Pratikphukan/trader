"""Benchmark: does passive buy-and-hold beat the active strategies?

Computes buy-and-hold returns (one entry fee, no churn) for:
  - the index ETF (NIFTYBEES) = "just hold the market"
  - an equal-weight basket of the whole watchlist
over the full available daily history and per rolling window, scaled to ₹25k.
"""
from __future__ import annotations

import logging
import statistics

from config.settings import SETTINGS
from trader.data.historical import GrowwHistoricalProvider

logging.basicConfig(level=logging.WARNING, format="%(levelname)-7s %(message)s")

CAPITAL = 25_000.0
FETCH_DAYS = 720
WINDOW_BARS = 120
STEP_BARS = 60

provider = GrowwHistoricalProvider()
symbols = list(SETTINGS.watchlist)
print(f"Fetching {len(symbols)} symbols + index x {FETCH_DAYS}d daily ...")
history = {s: provider.get_candles(s, interval="1d", days=FETCH_DAYS) for s in symbols}
history = {s: df for s, df in history.items() if not df.empty}
index_df = provider.get_candles(SETTINGS.regime.index_symbol, interval="1d", days=FETCH_DAYS)


def hold_return(df, start=None, end=None) -> float | None:
    """Simple close-to-close return over [start, end]."""
    sl = df.loc[start:end] if (start is not None or end is not None) else df
    if len(sl) < 2:
        return None
    first, last = float(sl["close"].iloc[0]), float(sl["close"].iloc[-1])
    return (last - first) / first if first else None


def basket_return(start=None, end=None) -> float | None:
    rets = [r for df in history.values() if (r := hold_return(df, start, end)) is not None]
    return statistics.mean(rets) if rets else None


# Full period.
idx_full = hold_return(index_df)
bask_full = basket_return()
print("\n=== Full period buy-and-hold (₹25k) ===")
print(f"  NIFTYBEES (index ETF):  {idx_full*100:+6.1f}%  =  ₹{idx_full*CAPITAL:+,.0f}")
print(f"  Watchlist equal-weight: {bask_full*100:+6.1f}%  =  ₹{bask_full*CAPITAL:+,.0f}")

# Per window (same windows as validate_windows.py).
calendar = list(index_df.index)
windows = []
i = 0
while i + WINDOW_BARS < len(calendar):
    windows.append((calendar[i], calendar[i + WINDOW_BARS]))
    i += STEP_BARS

print(f"\n=== Per-window buy-and-hold P&L on ₹25k ({len(windows)} windows) ===")
head = f"{'benchmark':22s}" + "".join(f"{f'w{n+1}':>9s}" for n in range(len(windows))) + f"{'mean':>9s}{'+ve':>6s}"
print(head)
print("-" * len(head))
for label, fn in (("NIFTYBEES (market)", lambda s, e: hold_return(index_df, s, e)),
                  ("watchlist basket", lambda s, e: basket_return(s, e))):
    pnls = []
    cells = []
    for (s, e) in windows:
        r = fn(s, e)
        pnl = 0.0 if r is None else r * CAPITAL
        pnls.append(pnl)
        cells.append(f"{pnl:>9.0f}")
    pos = sum(1 for p in pnls if p > 0)
    print(f"{label:22s}" + "".join(cells) + f"{statistics.mean(pnls):>9.0f}{pos:>3d}/{len(pnls)}")

print("\nCompare: best active strategy (sma, regime ON) averaged +156/window, 2/4 positive.")

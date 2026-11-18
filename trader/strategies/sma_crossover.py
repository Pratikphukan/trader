"""Simple Moving Average crossover — the canonical 'hello world' strategy.

Rule:
  - BUY  when fast SMA crosses above slow SMA (golden cross), if flat.
  - SELL when fast SMA crosses below slow SMA (death cross), if long.
  - HOLD otherwise.

It's not a money-printer — it whipsaws in sideways markets — but it's a
clean, debuggable baseline that proves your end-to-end pipeline works.
"""
from __future__ import annotations

import pandas as pd

from config.settings import SETTINGS
from trader.regime import MarketRegime
from trader.strategies.base import Signal, SignalAction, Strategy


class SMACrossover(Strategy):
    name = "sma"
    # Trend-following — only buy when the broader market is rising.
    # In a bear or sideways regime, crossovers are mostly whipsaws.
    buy_allowed_regimes = (MarketRegime.BULL,)

    def __init__(self, fast: int | None = None, slow: int | None = None) -> None:
        self.fast = fast or SETTINGS.strategy.sma_fast
        self.slow = slow or SETTINGS.strategy.sma_slow
        if self.fast >= self.slow:
            raise ValueError("fast period must be strictly less than slow period.")

    def warmup_bars(self) -> int:
        return self.slow + 2  # need at least 2 bars after the slow SMA settles

    def generate_signal(
        self,
        symbol: str,
        candles: pd.DataFrame,
        current_position_qty: int,
    ) -> Signal:
        if len(candles) < self.warmup_bars():
            return Signal(symbol, SignalAction.HOLD, "warming up")

        closes = candles["close"]
        fast_sma = closes.rolling(self.fast).mean()
        slow_sma = closes.rolling(self.slow).mean()

        # Compare last two bars to detect a crossover (not just a state).
        fast_now, fast_prev = fast_sma.iloc[-1], fast_sma.iloc[-2]
        slow_now, slow_prev = slow_sma.iloc[-1], slow_sma.iloc[-2]
        price = float(closes.iloc[-1])

        crossed_up = fast_prev <= slow_prev and fast_now > slow_now
        crossed_down = fast_prev >= slow_prev and fast_now < slow_now

        if crossed_up and current_position_qty == 0:
            return Signal(
                symbol, SignalAction.BUY,
                reason=f"golden cross (SMA{self.fast}={fast_now:.2f} > SMA{self.slow}={slow_now:.2f})",
                reference_price=price,
            )
        if crossed_down and current_position_qty > 0:
            return Signal(
                symbol, SignalAction.SELL,
                reason=f"death cross (SMA{self.fast}={fast_now:.2f} < SMA{self.slow}={slow_now:.2f})",
                reference_price=price,
            )
        return Signal(symbol, SignalAction.HOLD, "no crossover")

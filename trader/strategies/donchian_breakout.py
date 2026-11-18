"""Donchian channel breakout — the classic 'Turtle Trader' strategy.

Rule:
  - BUY  when close breaks above the highest high of the last `entry_window` bars.
  - SELL when close breaks below the lowest low of the last `exit_window` bars.
  - Asymmetric windows are the trick: enter on big breakouts, exit fast.

Why this exists in your watchlist:
  Trend-following catches the rare large moves that mean-reversion gives up on.
  In a portfolio of strategies, this is the one that quietly loses small money
  most of the year and then makes everything in the 2 months when a name trends
  hard. It complements RSI/Bollinger rather than competing with them.
"""
from __future__ import annotations

import pandas as pd

from trader.regime import MarketRegime
from trader.strategies.base import Signal, SignalAction, Strategy


class DonchianBreakout(Strategy):
    name = "donchian"
    # Trend-following — breakouts only mean something in trending regimes.
    buy_allowed_regimes = (MarketRegime.BULL,)

    def __init__(self, entry_window: int = 20, exit_window: int = 10) -> None:
        if entry_window < exit_window:
            raise ValueError("entry_window should be >= exit_window for asymmetric exits.")
        self.entry_window = entry_window
        self.exit_window = exit_window

    def warmup_bars(self) -> int:
        return self.entry_window + 1

    def generate_signal(
        self,
        symbol: str,
        candles: pd.DataFrame,
        current_position_qty: int,
    ) -> Signal:
        if len(candles) < self.warmup_bars():
            return Signal(symbol, SignalAction.HOLD, "warming up")

        close = float(candles["close"].iloc[-1])
        # Exclude the current bar from the lookback so we compare today's close
        # to the prior N bars' high/low, not to itself.
        prior = candles.iloc[:-1]
        upper = float(prior["high"].tail(self.entry_window).max())
        lower = float(prior["low"].tail(self.exit_window).min())

        if current_position_qty == 0 and close > upper:
            return Signal(
                symbol, SignalAction.BUY,
                reason=f"breakout: close {close:.2f} > {self.entry_window}d high {upper:.2f}",
                reference_price=close,
            )
        if current_position_qty > 0 and close < lower:
            return Signal(
                symbol, SignalAction.SELL,
                reason=f"breakdown: close {close:.2f} < {self.exit_window}d low {lower:.2f}",
                reference_price=close,
            )
        return Signal(symbol, SignalAction.HOLD, "inside channel")

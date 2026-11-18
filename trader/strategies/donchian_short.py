"""Donchian channel breakout — SHORT side. Backtest-only research strategy.

This is the mirror image of DonchianBreakout. Where the long version buys
breakouts above the N-day high, this SHORTS breakdowns below the N-day low and
covers when price snaps back above a shorter-window high.

  - SELL (open short) when close breaks BELOW the lowest low of the last
    `entry_window` bars, and we are currently flat.
  - BUY  (cover short) when close breaks ABOVE the highest high of the last
    `exit_window` bars, and we are currently short.
  - Asymmetric windows: enter on a big breakdown, cover fast on a bounce.

IMPORTANT — why this is NOT in the main strategy registry:
  The live/paper engine and RiskManager are deliberately long-only (a SELL with
  no existing long is rejected). They cannot and must not short real money. This
  strategy exists purely so `trader.backtest_short` can answer the research
  question "would shorting have made money in this bear market?" — it is never
  reachable from the live engine.

Signal vocabulary reuse:
  We reuse SELL to mean "open short" and BUY to mean "cover short". The short
  backtest runner interprets them in that context (it tracks negative
  positions). Do not feed this strategy to the long-only backtest/engine.
"""
from __future__ import annotations

import pandas as pd

from trader.regime import MarketRegime
from trader.strategies.base import Signal, SignalAction, Strategy


class DonchianShort(Strategy):
    name = "donchian_short"

    # Trend-following on the short side only makes sense when the broad market
    # is falling. The short backtest gates SELL-to-open by this set.
    short_allowed_regimes = (MarketRegime.BEAR,)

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
        # Exclude the current bar so we compare today's close to the prior N bars.
        prior = candles.iloc[:-1]
        lower = float(prior["low"].tail(self.entry_window).min())
        upper = float(prior["high"].tail(self.exit_window).max())

        # Flat -> open a short on a downside breakdown.
        if current_position_qty == 0 and close < lower:
            return Signal(
                symbol, SignalAction.SELL,
                reason=f"breakdown: close {close:.2f} < {self.entry_window}d low {lower:.2f}",
                reference_price=close,
            )
        # Short -> cover when price breaks back up through the exit window high.
        if current_position_qty < 0 and close > upper:
            return Signal(
                symbol, SignalAction.BUY,
                reason=f"cover: close {close:.2f} > {self.exit_window}d high {upper:.2f}",
                reference_price=close,
            )
        return Signal(symbol, SignalAction.HOLD, "inside channel")

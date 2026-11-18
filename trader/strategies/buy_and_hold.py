"""Buy-and-hold benchmark — the strategy you must beat to justify all the others.

Rule:
  - BUY each symbol on its first bar (equal weight).
  - HOLD forever. Never sell.

Why it's here:
  A trading bot that loses to buy-and-hold is worse than useless — you paid
  brokerage to underperform a checking account that invested in stocks. Always
  include this in comparisons. Many beautiful-looking strategies fail this bar.
"""
from __future__ import annotations

import pandas as pd

from trader.regime import MarketRegime
from trader.strategies.base import Signal, SignalAction, Strategy


class BuyAndHold(Strategy):
    name = "hold"
    # The benchmark. Stays unfiltered so it represents "always invested".
    buy_allowed_regimes = (
        MarketRegime.BULL, MarketRegime.BEAR,
        MarketRegime.SIDEWAYS, MarketRegime.UNKNOWN,
    )

    def warmup_bars(self) -> int:
        return 1

    def generate_signal(
        self,
        symbol: str,
        candles: pd.DataFrame,
        current_position_qty: int,
    ) -> Signal:
        if current_position_qty == 0:
            return Signal(
                symbol, SignalAction.BUY,
                reason="initial entry (buy-and-hold benchmark)",
                reference_price=float(candles["close"].iloc[-1]),
            )
        return Signal(symbol, SignalAction.HOLD, "holding forever")

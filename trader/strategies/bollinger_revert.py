"""Bollinger Band mean reversion — bet on snapbacks from extremes.

Rule:
  - BUY  when close drops below the lower band (price * 2 std devs below mean).
  - SELL when close reverts to the middle band (the mean).
  - Hard stop: SELL if close drops a further `stop_pct` below entry (cuts losers).

Why this is different from RSI:
  RSI is a momentum oscillator; Bollinger is a volatility band. RSI says "this
  has fallen a lot", Bollinger says "this has fallen a lot RELATIVE to recent
  volatility". The second filter is what stops you buying every dip in a
  high-volatility regime where dips keep getting deeper.
"""
from __future__ import annotations

import pandas as pd

from trader.regime import MarketRegime
from trader.strategies.base import Signal, SignalAction, Strategy


class BollingerReversion(Strategy):
    name = "bollinger"
    # Pure mean reversion — works best in sideways markets where the band
    # walls actually contain price. Bull-trend dips often blow through the
    # lower band and keep going.
    buy_allowed_regimes = (MarketRegime.SIDEWAYS,)

    def __init__(self, window: int = 20, num_std: float = 2.0, stop_pct: float = 0.05) -> None:
        self.window = window
        self.num_std = num_std
        self.stop_pct = stop_pct
        # The strategy needs to remember entry price per symbol for the hard stop.
        # Per-symbol state is okay for backtest+paper since they run single-threaded.
        self._entry_price: dict[str, float] = {}

    def warmup_bars(self) -> int:
        return self.window + 2

    def generate_signal(
        self,
        symbol: str,
        candles: pd.DataFrame,
        current_position_qty: int,
    ) -> Signal:
        if len(candles) < self.warmup_bars():
            return Signal(symbol, SignalAction.HOLD, "warming up")

        closes = candles["close"]
        mean = float(closes.rolling(self.window).mean().iloc[-1])
        std = float(closes.rolling(self.window).std().iloc[-1])
        lower = mean - self.num_std * std
        price = float(closes.iloc[-1])

        if current_position_qty == 0:
            if price < lower:
                self._entry_price[symbol] = price
                return Signal(
                    symbol, SignalAction.BUY,
                    reason=f"below lower band: {price:.2f} < {lower:.2f}",
                    reference_price=price,
                )
            return Signal(symbol, SignalAction.HOLD, f"{price:.2f} inside bands")

        # Long position management.
        entry = self._entry_price.get(symbol, price)
        if price <= entry * (1 - self.stop_pct):
            self._entry_price.pop(symbol, None)
            return Signal(
                symbol, SignalAction.SELL,
                reason=f"hard stop: {price:.2f} <= entry {entry:.2f} * (1 - {self.stop_pct})",
                reference_price=price,
            )
        if price >= mean:
            self._entry_price.pop(symbol, None)
            return Signal(
                symbol, SignalAction.SELL,
                reason=f"reverted to mean: {price:.2f} >= {mean:.2f}",
                reference_price=price,
            )
        return Signal(symbol, SignalAction.HOLD, f"{price:.2f} below mean {mean:.2f}")

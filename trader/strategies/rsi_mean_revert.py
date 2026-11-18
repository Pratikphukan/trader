"""RSI mean-reversion — bets that overextended moves snap back.

Rule:
  - BUY  when RSI dips below `oversold` (default 30), if flat.
  - SELL when RSI rises back above 50 (mean), if long.
  - SELL on stop if RSI keeps falling past 20 (cut losers fast).

Mean reversion works better than trend-following in choppy markets and
range-bound large-caps, which is most of Nifty 50 most of the time.
"""
from __future__ import annotations

import pandas as pd

from config.settings import SETTINGS
from trader.regime import MarketRegime
from trader.strategies.base import Signal, SignalAction, Strategy


def _rsi(closes: pd.Series, period: int) -> pd.Series:
    """Wilder's RSI — the textbook definition, not the SMA shortcut."""
    delta = closes.diff()
    gains = delta.clip(lower=0)
    losses = -delta.clip(upper=0)
    avg_gain = gains.ewm(alpha=1 / period, adjust=False).mean()
    avg_loss = losses.ewm(alpha=1 / period, adjust=False).mean()
    rs = avg_gain / avg_loss.replace(0, pd.NA)
    return 100 - (100 / (1 + rs))


class RSIMeanReversion(Strategy):
    name = "rsi"
    # Mean reversion: avoid bear markets where "oversold" keeps getting more oversold.
    # Allowed in bull (buy-the-dip) and sideways (the natural habitat).
    buy_allowed_regimes = (MarketRegime.BULL, MarketRegime.SIDEWAYS)

    def __init__(
        self,
        period: int | None = None,
        oversold: float | None = None,
        overbought: float | None = None,
        hard_stop: float = 20.0,
    ) -> None:
        self.period = period or SETTINGS.strategy.rsi_period
        self.oversold = oversold or SETTINGS.strategy.rsi_oversold
        self.overbought = overbought or SETTINGS.strategy.rsi_overbought
        self.hard_stop = hard_stop

    def warmup_bars(self) -> int:
        return self.period * 3  # EMA-based RSI needs a few cycles to stabilize

    def generate_signal(
        self,
        symbol: str,
        candles: pd.DataFrame,
        current_position_qty: int,
    ) -> Signal:
        if len(candles) < self.warmup_bars():
            return Signal(symbol, SignalAction.HOLD, "warming up")

        rsi = _rsi(candles["close"], self.period)
        rsi_now = float(rsi.iloc[-1])
        price = float(candles["close"].iloc[-1])

        if pd.isna(rsi_now):
            return Signal(symbol, SignalAction.HOLD, "RSI unavailable")

        if current_position_qty == 0 and rsi_now < self.oversold:
            return Signal(
                symbol, SignalAction.BUY,
                reason=f"RSI={rsi_now:.1f} < oversold {self.oversold}",
                reference_price=price,
            )

        if current_position_qty > 0:
            # Hard stop — RSI kept falling, get out before it gets worse.
            if rsi_now < self.hard_stop:
                return Signal(
                    symbol, SignalAction.SELL,
                    reason=f"hard stop: RSI={rsi_now:.1f} < {self.hard_stop}",
                    reference_price=price,
                )
            # Profitable exit — RSI reverted past the midline.
            if rsi_now > 50:
                return Signal(
                    symbol, SignalAction.SELL,
                    reason=f"RSI reverted to {rsi_now:.1f}",
                    reference_price=price,
                )

        return Signal(symbol, SignalAction.HOLD, f"RSI={rsi_now:.1f} in range")

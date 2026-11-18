"""Market regime classification — is the broader market trending up, down, or chopping?

The detector takes a price series for a market proxy (Nifty 50 ETF by default)
and labels each bar as BULL / BEAR / SIDEWAYS. Strategies then declare which
regimes they should run in; signals generated outside those regimes are
suppressed by the engine.

Classification logic (intentionally simple):
  - fast SMA = 20-period, slow SMA = 50-period
  - slope_now = slow_sma[-1] - slow_sma[-slope_lookback]
  - BULL     if close > slow_sma AND slope_now > 0
  - BEAR     if close < slow_sma AND slope_now < 0
  - SIDEWAYS otherwise (mixed signals → no strong trend)

This is the textbook "trend-or-not" filter. It won't catch fast reversals,
but it cuts out the biggest single source of losses for long-only bots:
buying mean-reversion dips during a sustained bear market.

NO LOOKAHEAD: every label at time T uses only candles[<=T]. Always sliced
fresh by the engine/backtest.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

import pandas as pd


class MarketRegime(str, Enum):
    BULL = "BULL"
    BEAR = "BEAR"
    SIDEWAYS = "SIDEWAYS"
    # Returned when the index series is too short to classify. Strategies
    # treat this as "don't trade" by default to avoid acting on noise during warmup.
    UNKNOWN = "UNKNOWN"


@dataclass
class RegimeDetector:
    fast_window: int = 20
    slow_window: int = 50
    slope_lookback: int = 10

    def warmup_bars(self) -> int:
        return self.slow_window + self.slope_lookback

    def classify(self, index_candles: pd.DataFrame) -> MarketRegime:
        """Classify the most recent bar in `index_candles`.

        The input must contain a 'close' column and be sorted by time ascending.
        Use a slice ending at the bar you want to classify — never pass future bars.
        """
        if len(index_candles) < self.warmup_bars():
            return MarketRegime.UNKNOWN

        closes = index_candles["close"]
        slow_sma = closes.rolling(self.slow_window).mean()
        slow_now = float(slow_sma.iloc[-1])
        slow_prev = float(slow_sma.iloc[-1 - self.slope_lookback])
        slope = slow_now - slow_prev
        close = float(closes.iloc[-1])

        if close > slow_now and slope > 0:
            return MarketRegime.BULL
        if close < slow_now and slope < 0:
            return MarketRegime.BEAR
        return MarketRegime.SIDEWAYS

    def classify_series(self, index_candles: pd.DataFrame) -> pd.Series:
        """Classify every bar — useful for backtest summary / debug plots."""
        if len(index_candles) < self.warmup_bars():
            return pd.Series([MarketRegime.UNKNOWN] * len(index_candles),
                             index=index_candles.index)

        closes = index_candles["close"]
        slow_sma = closes.rolling(self.slow_window).mean()
        slow_prev = slow_sma.shift(self.slope_lookback)
        slope = slow_sma - slow_prev

        labels = pd.Series([MarketRegime.UNKNOWN] * len(closes), index=closes.index)
        bull_mask = (closes > slow_sma) & (slope > 0)
        bear_mask = (closes < slow_sma) & (slope < 0)
        labels[bull_mask] = MarketRegime.BULL
        labels[bear_mask] = MarketRegime.BEAR
        # Bars with enough history but not bull/bear are sideways.
        unknown_mask = slow_sma.isna() | slope.isna()
        sideways_mask = ~bull_mask & ~bear_mask & ~unknown_mask
        labels[sideways_mask] = MarketRegime.SIDEWAYS
        return labels

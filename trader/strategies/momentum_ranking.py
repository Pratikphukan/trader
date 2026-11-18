"""Cross-sectional momentum — buy what's outperforming, sell what's lagging.

This is structurally different from the other strategies. Instead of looking
at each symbol in isolation, it ranks ALL symbols by their N-day return and:
  - Holds the top `top_n` performers.
  - Sells anything that drops out of the top_n on rebalance day.
  - Rebalances every `rebalance_every` bars.

Why this often beats per-stock strategies on Indian large-caps:
  - Lower turnover → less brokerage drag (typically 1 rotation per week).
  - Capital is always in the strongest names, not split evenly.
  - Diversification by construction (you hold N at a time, never one).

The catch:
  Unlike the other strategies, this one needs to see ALL symbols together to
  produce a ranking. The framework gives strategies one symbol at a time, so
  this strategy maintains its own cross-symbol cache via `update_universe()`.
  The backtest/engine calls update_universe() before each round of signals.
"""
from __future__ import annotations

import pandas as pd

from trader.regime import MarketRegime
from trader.strategies.base import Signal, SignalAction, Strategy


class MomentumRanking(Strategy):
    name = "momentum"
    # "Buy what's strongest" only works when something IS strong.
    # In a bear market top-N is just "least bad" — usually still bleeds.
    buy_allowed_regimes = (MarketRegime.BULL, MarketRegime.SIDEWAYS)

    def __init__(
        self,
        lookback: int = 60,
        top_n: int = 2,
        rebalance_every: int = 5,
    ) -> None:
        self.lookback = lookback
        self.top_n = top_n
        self.rebalance_every = rebalance_every
        self._bars_since_rebalance = 0
        self._current_top: set[str] = set()
        self._universe_returns: dict[str, float] = {}

    def warmup_bars(self) -> int:
        return self.lookback + 1

    def update_universe(self, candles_by_symbol: dict[str, pd.DataFrame]) -> None:
        """Called once per bar by the engine/backtest before per-symbol signals.

        Recomputes the top-N ranking when due. Between rebalances this is a no-op,
        so we hold the existing basket steady (low turnover).
        """
        self._bars_since_rebalance += 1
        if self._bars_since_rebalance < self.rebalance_every and self._current_top:
            return

        ranked: list[tuple[str, float]] = []
        for sym, df in candles_by_symbol.items():
            if len(df) < self.lookback + 1:
                continue
            ret = float(df["close"].iloc[-1] / df["close"].iloc[-self.lookback - 1] - 1)
            ranked.append((sym, ret))
            self._universe_returns[sym] = ret

        ranked.sort(key=lambda x: x[1], reverse=True)
        self._current_top = {sym for sym, _ in ranked[: self.top_n]}
        self._bars_since_rebalance = 0

    def generate_signal(
        self,
        symbol: str,
        candles: pd.DataFrame,
        current_position_qty: int,
    ) -> Signal:
        if len(candles) < self.warmup_bars():
            return Signal(symbol, SignalAction.HOLD, "warming up")
        if not self._current_top:
            return Signal(symbol, SignalAction.HOLD, "no ranking yet")

        price = float(candles["close"].iloc[-1])
        ret = self._universe_returns.get(symbol, 0.0)
        in_top = symbol in self._current_top

        if in_top and current_position_qty == 0:
            return Signal(
                symbol, SignalAction.BUY,
                reason=f"in top {self.top_n} by {self.lookback}d return ({ret*100:+.1f}%)",
                reference_price=price,
            )
        if not in_top and current_position_qty > 0:
            return Signal(
                symbol, SignalAction.SELL,
                reason=f"dropped out of top {self.top_n} ({ret*100:+.1f}%)",
                reference_price=price,
            )
        return Signal(symbol, SignalAction.HOLD,
                      "holding top performer" if in_top else "skipping laggard")

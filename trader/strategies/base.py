"""Strategy interface — pure functions over price history.

Strategies are intentionally stateless w.r.t. broker/positions. They look at
price history and current position, then emit a Signal. The engine decides
what to do with it (respecting risk limits). This makes strategies trivial
to backtest and unit-test.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Optional

import pandas as pd

from trader.regime import MarketRegime


class SignalAction(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


@dataclass
class Signal:
    symbol: str
    action: SignalAction
    reason: str
    # Optional reference price the strategy thinks is fair. The engine
    # converts this into a LIMIT order with a small offset.
    reference_price: Optional[float] = None


class Strategy(ABC):
    """Implementations get a fresh history slice per call — keep them pure."""

    name: str = "abstract"

    # Which market regimes this strategy is allowed to BUY in. The engine
    # converts BUY signals to HOLD when the current regime isn't in this set.
    # SELL signals always pass through (closing positions is regime-agnostic).
    # Default: all regimes including UNKNOWN — safe backward-compatible behavior.
    # Override per strategy to express its natural fit.
    buy_allowed_regimes: tuple[MarketRegime, ...] = (
        MarketRegime.BULL,
        MarketRegime.BEAR,
        MarketRegime.SIDEWAYS,
        MarketRegime.UNKNOWN,
    )

    @abstractmethod
    def warmup_bars(self) -> int:
        """Minimum number of candles required before signals are valid."""

    @abstractmethod
    def generate_signal(
        self,
        symbol: str,
        candles: pd.DataFrame,
        current_position_qty: int,
    ) -> Signal:
        """Return a Signal given a DataFrame of recent candles (oldest first)."""

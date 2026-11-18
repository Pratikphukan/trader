"""Broker interface — every concrete broker (paper, Groww, future) implements this.

Keeping a narrow, opinionated interface lets the strategy and engine code stay
identical across paper and live execution. If you ever need to add Zerodha or
Upstox support, you implement this contract and nothing else changes.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Optional


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    LIMIT = "LIMIT"
    MARKET = "MARKET"


class OrderStatus(str, Enum):
    PENDING = "PENDING"
    FILLED = "FILLED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"


@dataclass
class Order:
    symbol: str
    side: OrderSide
    quantity: int
    order_type: OrderType
    price: Optional[float] = None  # required for LIMIT
    order_id: Optional[str] = None
    status: OrderStatus = OrderStatus.PENDING
    filled_quantity: int = 0
    average_fill_price: Optional[float] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    reject_reason: Optional[str] = None

    def __post_init__(self) -> None:
        if self.order_type == OrderType.LIMIT and self.price is None:
            raise ValueError("LIMIT order requires a price.")
        if self.quantity <= 0:
            raise ValueError("Order quantity must be positive.")


@dataclass
class Position:
    symbol: str
    quantity: int
    average_price: float
    last_price: float = 0.0

    @property
    def market_value(self) -> float:
        return self.quantity * self.last_price

    @property
    def unrealized_pnl(self) -> float:
        return (self.last_price - self.average_price) * self.quantity


class Broker(ABC):
    """Minimal interface every broker must implement."""

    @abstractmethod
    def place_order(self, order: Order) -> Order:
        """Submit an order. Returns the same Order with `order_id` and updated status."""

    @abstractmethod
    def cancel_order(self, order_id: str) -> bool:
        """Cancel a pending order. Returns True if cancelled successfully."""

    @abstractmethod
    def get_order(self, order_id: str) -> Optional[Order]:
        """Fetch latest state of an order."""

    @abstractmethod
    def get_positions(self) -> list[Position]:
        """Current open positions (intraday + holdings combined)."""

    @abstractmethod
    def get_cash_balance(self) -> float:
        """Free cash available to deploy (INR)."""

    @abstractmethod
    def get_ltp(self, symbol: str) -> float:
        """Last traded price for a symbol."""

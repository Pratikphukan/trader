"""PaperBroker — simulates order execution against live or replayed prices.

Design choices:
- LIMIT orders fill immediately if the limit price is at-or-better than LTP.
  Otherwise they sit pending until the next price update crosses the limit.
- MARKET orders fill instantly at LTP plus a configurable slippage.
- A flat per-order brokerage (₹20 — Groww's actual flat rate) plus STT (0.1%
  on sell side for delivery) is deducted from cash. This makes paper P&L
  closer to reality.
- All state is held in memory; persistence (so the bot survives restarts) is
  handled at a higher layer by the engine.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from typing import Callable, Optional

from trader.broker.base import (
    Broker,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
)

log = logging.getLogger(__name__)

# Groww charges ₹20 or 0.05% of order value (whichever is lower) for equity
# delivery; we model the flat ₹20 worst case. STT on sells is 0.1%.
BROKERAGE_PER_ORDER_INR = 20.0
STT_SELL_PCT = 0.001
MARKET_ORDER_SLIPPAGE_PCT = 0.001  # 10 bps — generous for liquid names


class PaperBroker(Broker):
    def __init__(
        self,
        starting_cash: float = 25_000.0,
        price_provider: Optional[Callable[[str], float]] = None,
    ) -> None:
        self._cash = starting_cash
        self._positions: dict[str, Position] = {}
        self._orders: dict[str, Order] = {}
        # Cumulative transaction costs paid (brokerage + STT). This is the
        # "cost drag" a strategy must overcome to be net-profitable.
        self._total_charges = 0.0
        # price_provider is injected so we can plug in either the live Groww
        # feed (paper-against-live) or a backtest replay function.
        self._price_provider = price_provider or (lambda _s: 0.0)
        self._last_prices: dict[str, float] = {}

    def set_price_provider(self, provider: Callable[[str], float]) -> None:
        self._price_provider = provider

    def update_price(self, symbol: str, price: float) -> None:
        """Push a new price in — triggers pending limit-order fills."""
        self._last_prices[symbol] = price
        if symbol in self._positions:
            self._positions[symbol].last_price = price
        self._try_fill_pending_orders(symbol, price)

    def get_ltp(self, symbol: str) -> float:
        if symbol in self._last_prices:
            return self._last_prices[symbol]
        return self._price_provider(symbol)

    def place_order(self, order: Order) -> Order:
        order.order_id = f"PAPER-{uuid.uuid4().hex[:10]}"
        order.created_at = datetime.now(timezone.utc)
        self._orders[order.order_id] = order

        if order.order_type == OrderType.MARKET:
            ltp = self.get_ltp(order.symbol)
            if ltp <= 0:
                order.status = OrderStatus.REJECTED
                order.reject_reason = "No LTP available for market order."
                log.warning("Rejected market order on %s — no price.", order.symbol)
                return order
            slip = 1 + MARKET_ORDER_SLIPPAGE_PCT * (1 if order.side == OrderSide.BUY else -1)
            self._fill(order, ltp * slip)
            return order

        ltp = self.get_ltp(order.symbol)
        if ltp > 0 and self._limit_crosses(order, ltp):
            self._fill(order, order.price)  # type: ignore[arg-type]
        else:
            log.info("Paper LIMIT %s %s %dx@%.2f pending (LTP=%.2f).",
                     order.side.value, order.symbol, order.quantity, order.price or 0, ltp)
        return order

    def cancel_order(self, order_id: str) -> bool:
        order = self._orders.get(order_id)
        if order and order.status == OrderStatus.PENDING:
            order.status = OrderStatus.CANCELLED
            return True
        return False

    def get_order(self, order_id: str) -> Optional[Order]:
        return self._orders.get(order_id)

    def get_positions(self) -> list[Position]:
        return [p for p in self._positions.values() if p.quantity != 0]

    def get_cash_balance(self) -> float:
        return self._cash

    def equity(self) -> float:
        """Total account value = cash + mark-to-market of positions."""
        return self._cash + sum(p.market_value for p in self._positions.values())

    def total_charges(self) -> float:
        """Cumulative brokerage + STT paid so far (the cost drag)."""
        return self._total_charges

    def _limit_crosses(self, order: Order, ltp: float) -> bool:
        if order.price is None:
            return False
        if order.side == OrderSide.BUY:
            return ltp <= order.price
        return ltp >= order.price

    def _try_fill_pending_orders(self, symbol: str, price: float) -> None:
        for order in list(self._orders.values()):
            if order.status != OrderStatus.PENDING or order.symbol != symbol:
                continue
            if self._limit_crosses(order, price):
                self._fill(order, order.price)  # type: ignore[arg-type]

    def _fill(self, order: Order, fill_price: float) -> None:
        notional = fill_price * order.quantity
        brokerage = BROKERAGE_PER_ORDER_INR
        stt = notional * STT_SELL_PCT if order.side == OrderSide.SELL else 0.0
        cost = notional + brokerage + stt if order.side == OrderSide.BUY else -(notional - brokerage - stt)

        # cost > 0 means cash leaves the account (BUY), cost < 0 means cash enters (SELL net).
        if order.side == OrderSide.BUY and self._cash < cost:
            order.status = OrderStatus.REJECTED
            order.reject_reason = f"Insufficient cash: need ₹{cost:.2f}, have ₹{self._cash:.2f}."
            log.warning(order.reject_reason)
            return

        self._cash -= cost
        self._total_charges += brokerage + stt
        order.status = OrderStatus.FILLED
        order.filled_quantity = order.quantity
        order.average_fill_price = fill_price

        self._apply_to_position(order, fill_price)
        log.info("PAPER FILL %s %s %dx@%.2f (cash=₹%.2f, equity=₹%.2f)",
                 order.side.value, order.symbol, order.quantity, fill_price,
                 self._cash, self.equity())

    def _apply_to_position(self, order: Order, fill_price: float) -> None:
        pos = self._positions.get(order.symbol)
        if pos is None:
            pos = Position(symbol=order.symbol, quantity=0, average_price=0.0, last_price=fill_price)
            self._positions[order.symbol] = pos

        if order.side == OrderSide.BUY:
            new_qty = pos.quantity + order.quantity
            pos.average_price = (
                (pos.average_price * pos.quantity + fill_price * order.quantity) / new_qty
                if new_qty > 0 else 0.0
            )
            pos.quantity = new_qty
        else:
            pos.quantity -= order.quantity
            if pos.quantity == 0:
                pos.average_price = 0.0
        pos.last_price = fill_price

    # ----------------- persistence -----------------
    def snapshot(self) -> dict:
        """Serialize all mutable state to a plain dict (JSON-friendly).

        Only PENDING orders are persisted — filled/cancelled/rejected orders are
        historical and already captured in the engine's JSONL audit log.
        """
        return {
            "cash": self._cash,
            "positions": [
                {
                    "symbol": p.symbol,
                    "quantity": p.quantity,
                    "average_price": p.average_price,
                    "last_price": p.last_price,
                }
                for p in self._positions.values()
            ],
            "last_prices": dict(self._last_prices),
            "pending_orders": [
                self._order_to_dict(o)
                for o in self._orders.values()
                if o.status == OrderStatus.PENDING
            ],
        }

    def restore(self, data: dict) -> None:
        self._cash = float(data.get("cash", self._cash))
        self._positions = {}
        for pd_ in data.get("positions", []):
            self._positions[pd_["symbol"]] = Position(
                symbol=pd_["symbol"],
                quantity=int(pd_["quantity"]),
                average_price=float(pd_["average_price"]),
                last_price=float(pd_.get("last_price", 0.0)),
            )
        self._last_prices = {k: float(v) for k, v in data.get("last_prices", {}).items()}
        self._orders = {}
        for od in data.get("pending_orders", []):
            o = self._order_from_dict(od)
            if o.order_id:
                self._orders[o.order_id] = o

    @staticmethod
    def _order_to_dict(o: Order) -> dict:
        return {
            "symbol": o.symbol,
            "side": o.side.value,
            "quantity": o.quantity,
            "order_type": o.order_type.value,
            "price": o.price,
            "order_id": o.order_id,
            "status": o.status.value,
            "filled_quantity": o.filled_quantity,
            "average_fill_price": o.average_fill_price,
            "created_at": o.created_at.isoformat() if o.created_at else None,
            "reject_reason": o.reject_reason,
        }

    @staticmethod
    def _order_from_dict(d: dict) -> Order:
        o = Order(
            symbol=d["symbol"],
            side=OrderSide(d["side"]),
            quantity=int(d["quantity"]),
            order_type=OrderType(d["order_type"]),
            price=d.get("price"),
        )
        o.order_id = d.get("order_id")
        o.status = OrderStatus(d.get("status", OrderStatus.PENDING.value))
        o.filled_quantity = int(d.get("filled_quantity", 0))
        o.average_fill_price = d.get("average_fill_price")
        o.reject_reason = d.get("reject_reason")
        created = d.get("created_at")
        if created:
            try:
                o.created_at = datetime.fromisoformat(created)
            except ValueError:
                pass
        return o

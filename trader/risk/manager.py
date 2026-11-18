"""RiskManager — the bot's brakes.

This sits between the strategy and the broker. Every order proposed by the
engine goes through `evaluate()`; only approved orders reach the broker.

Hard limits enforced:
  1. Max capital per position (cap on quantity).
  2. Max concurrent positions.
  3. Max daily realized loss → kill switch (no new buys for the rest of the day).
  4. Max daily orders → catches runaway loops.
  5. Min cash buffer → never deploy the last rupee.
  6. Allowed order types → no surprise market orders.

These are intentionally strict. The cost of being too cautious is missed
trades; the cost of being too loose is real money.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import date
from typing import Callable, Optional

from config.settings import RiskLimits, SETTINGS
from trader.broker.base import Order, OrderSide, OrderType, Position

log = logging.getLogger(__name__)


@dataclass
class RiskDecision:
    approved: bool
    quantity: int = 0
    reason: str = ""


@dataclass
class _DailyState:
    day: date
    orders_placed: int = 0
    realized_pnl: float = 0.0


@dataclass
class RiskManager:
    limits: RiskLimits = field(default_factory=lambda: SETTINGS.risk)
    # Injectable clock so backtests can advance "today" per simulated bar-date
    # (otherwise the whole backtest counts as one day and the daily order/loss
    # limits silently halt trading mid-run). Live/paper use the real date.
    clock: Callable[[], date] = date.today
    _today: Optional[_DailyState] = None

    def _state(self) -> _DailyState:
        today = self.clock()
        if self._today is None or self._today.day != today:
            self._today = _DailyState(day=today)
        return self._today

    def record_fill(self, side: OrderSide, fill_price: float, qty: int, avg_cost: float) -> None:
        """Update realized P&L on sells; buys don't realize P&L."""
        if side == OrderSide.SELL:
            self._state().realized_pnl += (fill_price - avg_cost) * qty

    # ----------------- persistence -----------------
    def snapshot(self) -> dict:
        s = self._state()
        return {
            "day": s.day.isoformat(),
            "orders_placed": s.orders_placed,
            "realized_pnl": s.realized_pnl,
        }

    def restore(self, data: dict) -> None:
        """Restore daily counters. If the saved day is not today, `_state()`
        will auto-reset on next access — so restarting on a new day correctly
        clears yesterday's order count and P&L (and re-arms the kill-switch)."""
        try:
            day = date.fromisoformat(data["day"])
        except (KeyError, ValueError, TypeError):
            return
        self._today = _DailyState(
            day=day,
            orders_placed=int(data.get("orders_placed", 0)),
            realized_pnl=float(data.get("realized_pnl", 0.0)),
        )

    def record_order_placed(self) -> None:
        self._state().orders_placed += 1

    def daily_pnl(self) -> float:
        return self._state().realized_pnl

    def kill_switch_tripped(self) -> bool:
        return self._state().realized_pnl <= -self.limits.max_daily_loss_inr

    def evaluate(
        self,
        side: OrderSide,
        symbol: str,
        reference_price: float,
        positions: list[Position],
        cash: float,
        order_type: OrderType = OrderType.LIMIT,
    ) -> RiskDecision:
        if order_type.value not in self.limits.allowed_order_types:
            return RiskDecision(False, reason=f"order type {order_type.value} not allowed")

        if reference_price <= 0:
            return RiskDecision(False, reason="invalid reference price")

        state = self._state()
        if state.orders_placed >= self.limits.max_daily_orders:
            return RiskDecision(False, reason="max_daily_orders reached")

        if side == OrderSide.SELL:
            held = next((p for p in positions if p.symbol == symbol), None)
            if held is None or held.quantity <= 0:
                return RiskDecision(False, reason="no position to sell")
            return RiskDecision(True, quantity=held.quantity, reason="closing position")

        # BUY path — most of the work happens here.
        if self.kill_switch_tripped():
            return RiskDecision(False, reason=f"daily loss kill-switch (P&L ₹{state.realized_pnl:.2f})")

        open_positions = [p for p in positions if p.quantity > 0]
        if any(p.symbol == symbol for p in open_positions):
            return RiskDecision(False, reason="already long this symbol")

        if len(open_positions) >= self.limits.max_concurrent_positions:
            return RiskDecision(False, reason="max_concurrent_positions reached")

        max_notional = min(
            self.limits.max_capital_per_position_inr,
            max(0.0, cash - self.limits.min_cash_buffer_inr),
        )
        if max_notional <= reference_price:
            return RiskDecision(False, reason=f"insufficient cash for 1 share at ₹{reference_price:.2f}")

        qty = int(max_notional // reference_price)
        if qty <= 0:
            return RiskDecision(False, reason="computed quantity = 0")

        return RiskDecision(True, quantity=qty, reason="approved")

"""GrowwBroker — real-money execution via the official growwapi SDK.

IMPORTANT:
- This wraps the v1.5.0 SDK as documented at https://groww.in/trade-api/docs/python-sdk.
- The SDK occasionally evolves; if you hit an AttributeError after upgrading
  growwapi, check the docs and update the calls below.
- Every method that talks to the network is wrapped in a try/except that maps
  failures to OrderStatus.REJECTED rather than crashing the engine. The engine
  treats rejection as "the order didn't happen" — safer than ambiguous state.
"""
from __future__ import annotations

import logging
from typing import Optional

from trader.broker.base import (
    Broker,
    Order,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
)

log = logging.getLogger(__name__)


class GrowwBroker(Broker):
    def __init__(self, client=None) -> None:
        from growwapi import GrowwAPI  # type: ignore
        if client is None:
            from trader.groww_auth import get_groww_client
            client = get_groww_client()
        self._client = client
        self._sdk = GrowwAPI  # for accessing enums like SEGMENT_CASH

    def place_order(self, order: Order) -> Order:
        if order.order_type != OrderType.LIMIT:
            order.status = OrderStatus.REJECTED
            order.reject_reason = "Only LIMIT orders permitted (see RiskLimits)."
            return order

        try:
            resp = self._client.place_order(
                trading_symbol=order.symbol,
                quantity=order.quantity,
                validity=self._sdk.VALIDITY_DAY,
                exchange=self._sdk.EXCHANGE_NSE,
                segment=self._sdk.SEGMENT_CASH,
                product=self._sdk.PRODUCT_CNC,  # CNC = delivery; switch to MIS for intraday
                order_type=self._sdk.ORDER_TYPE_LIMIT,
                transaction_type=(
                    self._sdk.TRANSACTION_TYPE_BUY
                    if order.side == OrderSide.BUY
                    else self._sdk.TRANSACTION_TYPE_SELL
                ),
                price=order.price,
            )
            # Response shape per docs typically contains an order_id / status.
            order.order_id = self._extract(resp, ("groww_order_id", "order_id", "orderId"))
            order.status = OrderStatus.PENDING
            log.info("LIVE order submitted: %s %s %dx@%.2f → id=%s",
                     order.side.value, order.symbol, order.quantity, order.price, order.order_id)
        except Exception as e:  # broad on purpose — never crash the engine on broker errors
            order.status = OrderStatus.REJECTED
            order.reject_reason = f"Groww API error: {e!r}"
            log.exception("place_order failed for %s", order.symbol)
        return order

    def cancel_order(self, order_id: str) -> bool:
        try:
            self._client.cancel_order(groww_order_id=order_id)  # type: ignore[attr-defined]
            return True
        except Exception:
            log.exception("cancel_order failed for %s", order_id)
            return False

    def get_order(self, order_id: str) -> Optional[Order]:
        try:
            orders = self._client.get_order_list(timeout=5)
        except Exception:
            log.exception("get_order_list failed")
            return None
        for raw in self._iter(orders):
            if self._extract(raw, ("groww_order_id", "order_id")) == order_id:
                return self._to_order(raw)
        return None

    def get_positions(self) -> list[Position]:
        try:
            raw_positions = self._client.get_positions_for_user(segment=self._sdk.SEGMENT_CASH)
        except Exception:
            log.exception("get_positions_for_user failed")
            return []

        out: list[Position] = []
        for r in self._iter(raw_positions):
            qty = int(self._extract(r, ("quantity", "net_quantity"), default=0) or 0)
            if qty == 0:
                continue
            out.append(Position(
                symbol=self._extract(r, ("trading_symbol", "symbol"), default=""),
                quantity=qty,
                average_price=float(self._extract(r, ("average_price", "avg_price"), default=0.0) or 0.0),
                last_price=float(self._extract(r, ("last_price", "ltp"), default=0.0) or 0.0),
            ))
        return out

    def get_cash_balance(self) -> float:
        # SDK exposes margin/balance; field name has shifted across versions.
        try:
            margin = self._client.get_margin_for_user(timeout=5)  # type: ignore[attr-defined]
            return float(self._extract(
                margin,
                ("net_available_margin", "available_margin", "net_margin"),
                default=0.0,
            ) or 0.0)
        except Exception:
            log.exception("get_margin_for_user failed; returning 0")
            return 0.0

    def get_ltp(self, symbol: str) -> float:
        # For LTP we typically use the feed in production; this method is a
        # fallback / REST-style price probe.
        try:
            quote = self._client.get_quote(
                exchange=self._sdk.EXCHANGE_NSE,
                segment=self._sdk.SEGMENT_CASH,
                trading_symbol=symbol,
            )  # type: ignore[attr-defined]
            return float(self._extract(quote, ("last_price", "ltp"), default=0.0) or 0.0)
        except Exception:
            log.exception("get_quote failed for %s", symbol)
            return 0.0

    @staticmethod
    def _extract(obj, keys, default=None):
        """Defensive getter — SDK returns dicts and sometimes pydantic models."""
        if obj is None:
            return default
        for k in keys:
            if isinstance(obj, dict) and k in obj:
                return obj[k]
            if hasattr(obj, k):
                return getattr(obj, k)
        return default

    @staticmethod
    def _iter(container):
        """Iterate over SDK list responses that may be wrapped in a dict."""
        if container is None:
            return []
        if isinstance(container, list):
            return container
        if isinstance(container, dict):
            for k in ("orders", "positions", "data", "results"):
                if k in container and isinstance(container[k], list):
                    return container[k]
        return []

    def _to_order(self, raw) -> Order:
        side_raw = (self._extract(raw, ("transaction_type", "side"), default="BUY") or "BUY").upper()
        status_raw = (self._extract(raw, ("order_status", "status"), default="PENDING") or "PENDING").upper()
        return Order(
            symbol=self._extract(raw, ("trading_symbol", "symbol"), default=""),
            side=OrderSide.BUY if side_raw == "BUY" else OrderSide.SELL,
            quantity=int(self._extract(raw, ("quantity",), default=0) or 0),
            order_type=OrderType.LIMIT,
            price=float(self._extract(raw, ("price",), default=0.0) or 0.0),
            order_id=self._extract(raw, ("groww_order_id", "order_id")),
            status=self._coerce_status(status_raw),
            filled_quantity=int(self._extract(raw, ("filled_quantity",), default=0) or 0),
            average_fill_price=self._extract(raw, ("average_fill_price", "average_price")),
        )

    @staticmethod
    def _coerce_status(s: str) -> OrderStatus:
        s = s.upper()
        if "FILL" in s and "PART" not in s:
            return OrderStatus.FILLED
        if "PART" in s:
            return OrderStatus.PARTIALLY_FILLED
        if "CANCEL" in s:
            return OrderStatus.CANCELLED
        if "REJECT" in s:
            return OrderStatus.REJECTED
        return OrderStatus.PENDING

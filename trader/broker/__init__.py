from trader.broker.base import Broker, Order, OrderSide, OrderStatus, OrderType, Position
from trader.broker.paper_broker import PaperBroker

__all__ = [
    "Broker",
    "Order",
    "OrderSide",
    "OrderStatus",
    "OrderType",
    "Position",
    "PaperBroker",
]


def get_broker(mode: str, **kwargs) -> Broker:
    """Factory: returns the right broker for the trading mode.

    Imports GrowwBroker lazily so paper mode works without growwapi installed.
    """
    mode = mode.lower()
    if mode == "paper":
        return PaperBroker(**kwargs)
    if mode == "live":
        from trader.broker.groww_broker import GrowwBroker
        return GrowwBroker(**kwargs)
    raise ValueError(f"Unknown trading mode: {mode!r}. Use 'paper' or 'live'.")

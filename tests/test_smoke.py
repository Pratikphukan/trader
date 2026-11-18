"""Smoke tests — confirm the wiring is sane. Run with: pytest"""
from __future__ import annotations

import pytest

from trader.broker.base import Order, OrderSide, OrderType, OrderStatus
from trader.broker.paper_broker import PaperBroker
from trader.data.historical import SyntheticHistoricalProvider
from trader.risk import RiskManager
from trader.strategies import get_strategy


def test_paper_broker_fills_at_limit():
    broker = PaperBroker(starting_cash=25_000)
    broker.update_price("RELIANCE", 1000.0)
    order = broker.place_order(Order(
        symbol="RELIANCE", side=OrderSide.BUY, quantity=2,
        order_type=OrderType.LIMIT, price=1001.0,  # above LTP → fills
    ))
    assert order.status == OrderStatus.FILLED
    assert order.filled_quantity == 2


def test_paper_broker_rejects_overspend():
    broker = PaperBroker(starting_cash=100)
    broker.update_price("TCS", 3000.0)
    order = broker.place_order(Order(
        symbol="TCS", side=OrderSide.BUY, quantity=1,
        order_type=OrderType.LIMIT, price=3001.0,
    ))
    assert order.status == OrderStatus.REJECTED


def test_risk_manager_caps_position_size():
    risk = RiskManager()
    decision = risk.evaluate(
        side=OrderSide.BUY, symbol="HDFCBANK", reference_price=1500.0,
        positions=[], cash=50_000,
    )
    assert decision.approved
    # quantity is capped by max_capital_per_position: floor(limit / price).
    expected = int(risk.limits.max_capital_per_position_inr // 1500)
    assert decision.quantity == expected


def test_risk_manager_blocks_when_max_positions_reached():
    from trader.broker.base import Position
    from config.settings import RiskLimits
    limits = RiskLimits(max_concurrent_positions=3)
    risk = RiskManager(limits=limits)
    positions = [
        Position("A", 1, 100, 100),
        Position("B", 1, 100, 100),
        Position("C", 1, 100, 100),
    ]
    decision = risk.evaluate(
        side=OrderSide.BUY, symbol="D", reference_price=100,
        positions=positions, cash=25_000,
    )
    assert not decision.approved
    assert "max_concurrent_positions" in decision.reason


@pytest.mark.parametrize("strategy_name", ["sma", "rsi"])
def test_strategies_run_on_synthetic_data(strategy_name):
    provider = SyntheticHistoricalProvider()
    df = provider.get_candles("RELIANCE", days=120)
    strategy = get_strategy(strategy_name)
    sig = strategy.generate_signal("RELIANCE", df, current_position_qty=0)
    assert sig.action.value in ("BUY", "SELL", "HOLD")

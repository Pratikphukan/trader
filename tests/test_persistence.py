"""Persistence round-trip tests for paper broker + risk manager."""
from __future__ import annotations

from datetime import date

from trader.broker.base import Order, OrderSide, OrderType, OrderStatus
from trader.broker.paper_broker import PaperBroker
from trader import persistence
from trader.risk import RiskManager


def _buy(broker: PaperBroker, symbol: str, price: float, qty: int) -> None:
    broker.update_price(symbol, price)
    broker.place_order(Order(
        symbol=symbol, side=OrderSide.BUY, quantity=qty,
        order_type=OrderType.LIMIT, price=price + 1,
    ))


def test_broker_snapshot_restore_roundtrip():
    b1 = PaperBroker(starting_cash=25_000)
    _buy(b1, "RELIANCE", 1000.0, 2)
    _buy(b1, "TCS", 2000.0, 1)
    snap = b1.snapshot()

    b2 = PaperBroker(starting_cash=999)  # different starting cash on purpose
    b2.restore(snap)
    assert abs(b2.get_cash_balance() - b1.get_cash_balance()) < 1e-6
    p1 = {p.symbol: (p.quantity, round(p.average_price, 4)) for p in b1.get_positions()}
    p2 = {p.symbol: (p.quantity, round(p.average_price, 4)) for p in b2.get_positions()}
    assert p1 == p2


def test_risk_snapshot_restore_same_day():
    r1 = RiskManager()
    r1.record_order_placed()
    r1.record_order_placed()
    r1.record_fill(OrderSide.SELL, fill_price=110, qty=2, avg_cost=100)  # +20 pnl
    snap = r1.snapshot()

    r2 = RiskManager()
    r2.restore(snap)
    assert r2.snapshot()["orders_placed"] == 2
    assert abs(r2.daily_pnl() - 20.0) < 1e-6


def test_risk_restore_old_day_resets():
    r = RiskManager()
    r.restore({"day": "2000-01-01", "orders_placed": 99, "realized_pnl": -1234.0})
    # Accessing state today should reset because the saved day is in the past.
    assert r.snapshot()["day"] == date.today().isoformat()
    assert r.snapshot()["orders_placed"] == 0
    assert r.daily_pnl() == 0.0


def test_save_and_load_state_file(tmp_path):
    broker = PaperBroker(starting_cash=25_000)
    _buy(broker, "INFY", 1500.0, 1)
    risk = RiskManager()
    risk.record_order_placed()

    path = persistence.state_path(tmp_path, "paper", "rsi")
    persistence.save_state(path, broker, risk, strategy="rsi", mode="paper")
    assert path.exists()

    data = persistence.load_state(path)
    assert data is not None
    assert data["strategy"] == "rsi"

    broker2 = PaperBroker(starting_cash=1)
    risk2 = RiskManager()
    broker2.restore(data["broker"])
    risk2.restore(data["risk"])
    assert abs(broker2.get_cash_balance() - broker.get_cash_balance()) < 1e-6
    assert risk2.snapshot()["orders_placed"] == 1


def test_load_missing_returns_none(tmp_path):
    assert persistence.load_state(tmp_path / "nope.json") is None


def test_lock_blocks_second_holder(tmp_path):
    path = persistence.state_path(tmp_path, "paper", "sma")
    lock = persistence.StateLock(path)
    lock.acquire()
    try:
        other = persistence.StateLock(path)
        # Same live PID is considered alive → second acquire must fail.
        try:
            other.acquire()
            assert False, "expected lock contention"
        except RuntimeError:
            pass
    finally:
        lock.release()
    # After release, a fresh acquire works.
    lock2 = persistence.StateLock(path)
    lock2.acquire()
    lock2.release()

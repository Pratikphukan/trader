import pytest

from us_invest.plan import CASH, Quote, Settings, amount_for_gross, brokerage_fee, make_plan
from us_invest.storage import record_buy, record_deposit

TARGETS = {"SPY": 35, "QQQ": 25, "NVDA": 10, "MSFT": 10, "GOOGL": 10, CASH: 10}
QUOTES = {
    "SPY": Quote(740.0, 0.5),
    "QQQ": Quote(670.0, 1.0),
    "NVDA": Quote(150.0, -1.0),
    "MSFT": Quote(470.0, 0.2),
    "GOOGL": Quote(290.0, 0.1),
}


def test_fee_is_larger_of_percent_or_minimum():
    s = Settings()
    assert brokerage_fee(50, s) == 1.0
    assert brokerage_fee(2000, s) == pytest.approx(2.0)


@pytest.mark.parametrize("gross", [5, 11, 100, 5000])
def test_amount_plus_fee_fits_gross(gross):
    s = Settings()
    amount = amount_for_gross(gross, s)
    assert amount + brokerage_fee(amount, s) <= gross + 1e-9


def test_buys_most_underweight_first_and_never_sells():
    plan = make_plan(TARGETS, {"QQQ": 0.06}, 58.87, QUOTES, budget_usd=50)
    assert [o.symbol for o in plan.orders][0] == "SPY"
    assert all(o.amount_usd > 0 for o in plan.orders)
    assert "QQQ" not in [o.symbol for o in plan.orders]  # already above target
    assert plan.spend_usd <= 50 + 1e-9


def test_respects_max_orders():
    plan = make_plan(TARGETS, {}, 1000.0, QUOTES, budget_usd=1000, settings=Settings(max_orders=2))
    assert len(plan.orders) == 2


def test_skips_symbol_that_jumped_too_much():
    quotes = {**QUOTES, "SPY": Quote(740.0, 20.0)}
    plan = make_plan(TARGETS, {}, 1000.0, quotes, budget_usd=300)
    assert "SPY" not in [o.symbol for o in plan.orders]
    assert any("SPY" in n and "Wait" in n for n in plan.notes)


def test_budget_capped_at_cash():
    plan = make_plan(TARGETS, {}, 40.0, QUOTES, budget_usd=500)
    assert plan.budget_usd == 40.0
    assert plan.spend_usd <= 40.0 + 1e-9
    assert any("more than your cash" in n for n in plan.notes)


def test_tiny_orders_are_skipped():
    plan = make_plan(TARGETS, {}, 12.0, QUOTES, budget_usd=12)
    assert plan.orders == []
    assert any("minimum order" in n or "No order" in n for n in plan.notes)


def test_zero_budget_buys_nothing():
    plan = make_plan(TARGETS, {}, 100.0, QUOTES, budget_usd=0)
    assert plan.orders == []


def test_targets_must_add_to_100():
    with pytest.raises(ValueError):
        make_plan({"SPY": 50, CASH: 10}, {}, 100.0, QUOTES, budget_usd=10)


def test_record_buy_updates_cash_and_shares():
    data = {"cash_usd": 100.0, "positions": {}, "trades": []}
    record_buy(data, "qqq", 40.0, 673.51, 1.13, when="2026-12-03")
    assert data["cash_usd"] == pytest.approx(58.87)
    assert data["positions"]["QQQ"] == pytest.approx(40 / 673.51)
    assert data["trades"][0]["symbol"] == "QQQ"


def test_record_buy_rejects_more_than_cash():
    data = {"cash_usd": 10.0, "positions": {}, "trades": []}
    with pytest.raises(ValueError):
        record_buy(data, "SPY", 50.0, 740.0, 1.0)


def test_deposit_adds_cash():
    data = {"cash_usd": 0.0, "positions": {}, "trades": []}
    record_deposit(data, 100.0)
    assert data["cash_usd"] == 100.0

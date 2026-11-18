"""Tests for the backtest-only short strategy and runner."""
from __future__ import annotations

import pandas as pd

from trader.backtest_short import run_short_backtest, _short_win_rate
from trader.strategies.donchian_short import DonchianShort


def _frame(closes: list[float]) -> pd.DataFrame:
    # Tight bands (high=low=close) keep breakdown/breakout deterministic so the
    # tests don't depend on an arbitrary intrabar spread.
    idx = pd.date_range("2026-01-01", periods=len(closes), freq="D")
    return pd.DataFrame({
        "open": closes,
        "high": closes,
        "low": closes,
        "close": closes,
        "volume": [1000] * len(closes),
    }, index=idx)


def test_short_opens_on_breakdown_when_flat():
    # Steady decline: today's close is the lowest of the window -> breakdown.
    df = _frame([100 - i for i in range(30)])
    sig = DonchianShort(entry_window=20, exit_window=10).generate_signal("X", df, 0)
    assert sig.action.value == "SELL"


def test_short_covers_on_breakout_when_short():
    # Decline then a sharp pop above the recent highs -> cover.
    closes = [100 - i for i in range(25)] + [80, 95, 110]
    df = _frame(closes)
    sig = DonchianShort(entry_window=20, exit_window=10).generate_signal("X", df, -10)
    assert sig.action.value == "BUY"


def test_short_holds_while_flat_and_no_breakdown():
    df = _frame([100 + i for i in range(30)])  # rising — no short setup
    sig = DonchianShort(entry_window=20, exit_window=10).generate_signal("X", df, 0)
    assert sig.action.value == "HOLD"


def test_short_backtest_profits_in_a_falling_market():
    # Monotonic decline: short opens after warmup and never covers (price keeps
    # falling) -> force-cover at the low -> profit. Regime filter off so the
    # synthetic single-name data isn't gated.
    df = _frame([200 - i for i in range(60)])
    summary = run_short_backtest(
        ["FALL"], days=60, starting_cash=25_000.0,
        history={"FALL": df}, use_regime_filter=False, write_csv=False,
    )
    assert summary["trades"] >= 2          # at least one open + one cover
    assert summary["pnl_inr"] > 0          # shorting a falling stock makes money
    assert summary["final_equity"] > 25_000.0


def test_short_win_rate_pairs_sell_then_buy():
    trades = [
        {"symbol": "A", "side": "SELL", "price": 100},
        {"symbol": "A", "side": "BUY", "price": 90},   # win: covered lower
        {"symbol": "A", "side": "SELL", "price": 80},
        {"symbol": "A", "side": "BUY", "price": 85},   # loss: covered higher
    ]
    res = _short_win_rate(trades)
    assert res["closed_round_trips"] == 2
    assert res["win_rate_pct"] == 50.0

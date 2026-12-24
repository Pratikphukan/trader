from datetime import date, timedelta

import pandas as pd
import pytest

from us_invest.indicators import (
    backfill_rows,
    beta,
    indicators_for_history,
    macd,
    max_drawdown,
    rsi,
    volatility,
    volume_ratio,
)
from us_invest.metrics import fetch_price_metrics


def test_rsi_handles_gain_loss_flat_and_short_series():
    assert rsi(list(range(15))) == pytest.approx(100.0)
    assert rsi(list(range(15, 0, -1))) == pytest.approx(0.0)
    assert rsi([10.0] * 15) is None
    assert rsi(list(range(14))) is None


def test_macd_requires_a_full_signal_and_returns_macd_and_signal():
    assert macd([10.0] * 34) == (None, None)
    line, signal = macd([10.0] * 35)
    assert line == pytest.approx(0.0)
    assert signal == pytest.approx(0.0)
    rising_line, rising_signal = macd(list(range(1, 36)))
    assert rising_line is not None and rising_line > 0
    assert rising_signal is not None and rising_signal > 0


def test_volume_ratio_uses_previous_twenty_and_handles_zero_volume():
    assert volume_ratio([10.0] * 20) is None
    assert volume_ratio([10.0] * 20 + [20.0]) == pytest.approx(2.0)
    assert volume_ratio([0.0] * 21) is None


def test_beta_matches_aligned_returns_and_requires_sixty_observations():
    market_returns = [0.01 if index % 2 == 0 else -0.005 for index in range(60)]
    market = [100.0]
    asset = [200.0]
    for market_return in market_returns:
        market.append(market[-1] * (1 + market_return))
        asset.append(asset[-1] * (1 + 2 * market_return))

    assert beta(asset, market) == pytest.approx(2.0)
    assert beta(asset[:-1], market[:-1]) is None
    assert beta([100.0] * 61, [100.0] * 61) is None


def test_max_drawdown_and_annualized_volatility():
    assert max_drawdown([100, 120, 90, 80, 110], period=5) == pytest.approx(-100 / 3)
    assert max_drawdown([100, 99, 98], period=5) is None

    closes = [100.0]
    for index in range(20):
        closes.append(closes[-1] * (1.01 if index % 2 == 0 else 0.99))
    assert volatility(closes) == pytest.approx(0.01 * (252 ** 0.5) * 100)
    assert volatility(closes[:-1]) is None


def _frame(closes, start=date(2026, 1, 1), volume=100.0):
    dates = [start + timedelta(days=index) for index in range(len(closes))]
    return pd.DataFrame({"Close": closes, "Volume": [volume] * len(closes)}, index=dates)


def test_indicators_for_history_uses_only_data_through_as_of_and_backfills_sixty_rows():
    closes = [100 + index * 0.5 for index in range(80)]
    spy = _frame([100 + index * 0.25 for index in range(80)])
    frame = _frame(closes)
    as_of = date(2026, 2, 10)

    before = indicators_for_history(frame, spy, as_of, symbol="msft")
    changed_future = frame.copy()
    changed_future.loc[changed_future.index[-1], "Close"] = 5000
    after = indicators_for_history(changed_future, spy, as_of, symbol="MSFT")
    assert before == after
    assert before is not None and before.symbol == "MSFT"
    assert before.date == as_of
    assert before.sma50 is None  # only observations through as_of are used

    long_frame = _frame([100 + index * 0.2 for index in range(120)])
    long_spy = _frame([100 + index * 0.1 for index in range(120)])
    rows = backfill_rows(long_frame, long_spy, symbol="MSFT")
    assert len(rows) == 60
    assert rows[0].date == long_frame.index[-60]
    assert rows[-1].date == long_frame.index[-1]

    short = backfill_rows(_frame(list(range(1, 31))), _frame(list(range(1, 31))), symbol="ANT")
    assert len(short) == 30
    assert all(row.sma200 is None for row in short)


def test_fetch_price_metrics_keeps_downloaded_frame_without_a_second_request():
    calls = []
    history = _frame([10.0, 11.0, 12.0])

    class FakeTicker:
        def history(self, **kwargs):
            calls.append(kwargs)
            return history

    result = fetch_price_metrics(
        ["MSFT"], ticker_factory=lambda _symbol: FakeTicker(), sleep=lambda _seconds: None
    )

    assert len(calls) == 1
    assert calls[0]["period"] == "1y"
    assert list(result["MSFT"].price_history["Close"]) == [10.0, 11.0, 12.0]
    assert list(result["MSFT"].price_history["Volume"]) == [100.0, 100.0, 100.0]

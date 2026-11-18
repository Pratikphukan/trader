"""Regression tests for GrowwHistoricalProvider._normalize.

_normalize is a staticmethod, so we can exercise it without authenticating.
The key regression: a candle with a null volume must not crash the int cast
(this previously blew up warm-up with IntCastingNaNError).
"""
from __future__ import annotations

import numpy as np

from trader.data.historical import GrowwHistoricalProvider as G


def test_null_volume_becomes_zero_not_crash():
    rows = [
        ["2026-05-01 00:00:00", 100, 101, 99, 100.5, 1000],
        ["2026-05-02 00:00:00", 100.5, 102, 100, 101.0, None],  # missing volume
    ]
    df = G._normalize({"candles": rows})
    assert len(df) == 2
    assert df["volume"].dtype == np.int64 or str(df["volume"].dtype).startswith("int")
    assert int(df.iloc[1]["volume"]) == 0


def test_null_open_on_every_row_is_backfilled_not_dropped():
    # Groww daily candles currently return open=None on every row. These rows
    # must be KEPT (open backfilled from close), not dropped — otherwise the whole
    # symbol comes back empty and backtests raise "No historical data".
    rows = [
        ["2026-05-01 00:00:00", None, 101, 99, 100.5, 1000],
        ["2026-05-02 00:00:00", None, 102, 100, 101.0, 2000],
    ]
    df = G._normalize({"candles": rows})
    assert len(df) == 2
    assert df.iloc[0]["open"] == 100.5  # backfilled from close
    assert df.iloc[1]["open"] == 101.0
    assert not df.isna().any().any()


def test_row_with_no_price_is_dropped():
    rows = [
        ["2026-05-01 00:00:00", 100, 101, 99, 100.5, 1000],
        ["2026-05-03 00:00:00", 101, 103, 100, None, 500],  # missing close
    ]
    df = G._normalize({"candles": rows})
    assert len(df) == 1
    assert df.iloc[0]["close"] == 100.5


def test_seven_column_rows_are_trimmed_to_six():
    # Newer API returns an extra Open-Interest column; we keep the first six.
    rows = [
        ["2026-05-01 00:00:00", 100, 101, 99, 100.5, 1000, 42],
        ["2026-05-02 00:00:00", 100.5, 102, 100, 101.0, 2000, 43],
    ]
    df = G._normalize({"candles": rows})
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
    assert len(df) == 2


def test_empty_candles_returns_empty_frame():
    df = G._normalize({"candles": []})
    assert df.empty
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]

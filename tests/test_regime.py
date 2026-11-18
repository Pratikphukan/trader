"""Regime detector — no-lookahead and classification correctness."""
from __future__ import annotations

import numpy as np
import pandas as pd

from trader.regime import MarketRegime, RegimeDetector


def _make_df(closes: list[float]) -> pd.DataFrame:
    idx = pd.date_range("2024-01-01", periods=len(closes), freq="B")
    return pd.DataFrame({"close": closes}, index=idx)


def test_unknown_when_insufficient_data():
    d = RegimeDetector()
    df = _make_df([100.0] * 5)
    assert d.classify(df) == MarketRegime.UNKNOWN


def test_classifies_clean_uptrend_as_bull():
    d = RegimeDetector(slow_window=20, slope_lookback=5)
    # Smooth rising series — close above SMA and SMA rising.
    closes = list(np.linspace(100, 200, 80))
    df = _make_df(closes)
    assert d.classify(df) == MarketRegime.BULL


def test_classifies_clean_downtrend_as_bear():
    d = RegimeDetector(slow_window=20, slope_lookback=5)
    closes = list(np.linspace(200, 100, 80))
    df = _make_df(closes)
    assert d.classify(df) == MarketRegime.BEAR


def test_classifies_flat_series_as_sideways():
    d = RegimeDetector(slow_window=20, slope_lookback=5)
    closes = [100.0] * 80
    df = _make_df(closes)
    # Slope is exactly 0 → not bull and not bear → sideways.
    assert d.classify(df) == MarketRegime.SIDEWAYS


def test_classify_series_has_no_lookahead():
    """For every bar T, classification must equal classify(df.loc[:T])."""
    d = RegimeDetector(slow_window=20, slope_lookback=5)
    closes = list(np.linspace(100, 200, 80)) + list(np.linspace(200, 100, 80))
    df = _make_df(closes)
    series = d.classify_series(df)
    # Spot-check a handful of bars to keep this fast.
    for i in (30, 60, 100, 140):
        ts = df.index[i]
        assert series.loc[ts] == d.classify(df.loc[:ts])

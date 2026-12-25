"""Pure price-based indicator calculations and history-row builders."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date, datetime
from statistics import pstdev
from typing import Any, Iterable, Sequence

TRADING_DAYS_PER_YEAR = 252


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _prices(values: Iterable[Any]) -> list[float]:
    result = []
    for value in values:
        number = _finite(value)
        if number is not None:
            result.append(number)
    return result


def _returns(closes: Sequence[float]) -> list[float]:
    return [current / previous - 1 for previous, current in zip(closes, closes[1:]) if previous > 0]


def rsi(closes: Sequence[Any], period: int = 14) -> float | None:
    """Return Wilder RSI; flat windows are missing and gain-only windows equal 100."""
    prices = _prices(closes)
    if period < 1 or len(prices) < period + 1:
        return None
    changes = [current - previous for previous, current in zip(prices, prices[1:])]
    gains = [max(change, 0.0) for change in changes]
    losses = [max(-change, 0.0) for change in changes]
    average_gain = sum(gains[:period]) / period
    average_loss = sum(losses[:period]) / period
    for gain, loss in zip(gains[period:], losses[period:]):
        average_gain = ((period - 1) * average_gain + gain) / period
        average_loss = ((period - 1) * average_loss + loss) / period
    if average_gain == 0 and average_loss == 0:
        return None
    if average_loss == 0:
        return 100.0
    if average_gain == 0:
        return 0.0
    relative_strength = average_gain / average_loss
    return 100 - 100 / (1 + relative_strength)


def _ema(values: Sequence[float], period: int) -> list[float | None]:
    result: list[float | None] = [None] * len(values)
    if len(values) < period:
        return result
    current = sum(values[:period]) / period
    result[period - 1] = current
    multiplier = 2 / (period + 1)
    for index in range(period, len(values)):
        current = (values[index] - current) * multiplier + current
        result[index] = current
    return result


def macd(
    closes: Sequence[Any], fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[float | None, float | None]:
    """Return latest MACD and signal line, both None until a full signal exists."""
    prices = _prices(closes)
    if fast < 1 or slow <= fast or signal < 1 or len(prices) < slow + signal:
        return None, None
    fast_ema = _ema(prices, fast)
    slow_ema = _ema(prices, slow)
    macd_values: list[float] = []
    for fast_value, slow_value in zip(fast_ema, slow_ema):
        if fast_value is not None and slow_value is not None:
            macd_values.append(fast_value - slow_value)
    signal_values = _ema(macd_values, signal)
    if not macd_values or not signal_values or signal_values[-1] is None:
        return None, None
    return macd_values[-1], signal_values[-1]


def volume_ratio(volumes: Sequence[Any], period: int = 20) -> float | None:
    """Latest volume divided by the mean of the preceding `period` volumes."""
    values = [_finite(value) for value in volumes]
    if period < 1 or len(values) < period + 1 or any(value is None for value in values[-(period + 1):]):
        return None
    baseline = sum(values[-(period + 1):-1]) / period  # type: ignore[arg-type]
    if baseline <= 0:
        return None
    return values[-1] / baseline  # type: ignore[operator]


def beta(closes: Sequence[Any], spy_closes: Sequence[Any], minimum_returns: int = 60) -> float | None:
    """Return covariance/variance of aligned daily returns against SPY."""
    asset = _prices(closes)
    benchmark = _prices(spy_closes)
    count = min(len(asset), len(benchmark))
    if count < minimum_returns + 1:
        return None
    asset_returns = _returns(asset[-count:])
    benchmark_returns = _returns(benchmark[-count:])
    if len(asset_returns) != len(benchmark_returns) or len(asset_returns) < minimum_returns:
        return None
    benchmark_mean = sum(benchmark_returns) / len(benchmark_returns)
    asset_mean = sum(asset_returns) / len(asset_returns)
    variance = sum((value - benchmark_mean) ** 2 for value in benchmark_returns)
    if variance == 0:
        return None
    covariance = sum(
        (asset_return - asset_mean) * (market_return - benchmark_mean)
        for asset_return, market_return in zip(asset_returns, benchmark_returns)
    )
    return covariance / variance


def max_drawdown(closes: Sequence[Any], period: int = 60) -> float | None:
    """Return the worst peak-to-trough drawdown percentage in the trailing window."""
    prices = _prices(closes)
    if period < 2 or len(prices) < period:
        return None
    peak = prices[-period]
    worst = 0.0
    for price in prices[-period:]:
        peak = max(peak, price)
        if peak > 0:
            worst = min(worst, price / peak - 1)
    return worst * 100


def volatility(closes: Sequence[Any], period: int = 20, annualize: bool = True) -> float | None:
    """Return standard deviation of daily returns as percent, annualized by sqrt(252)."""
    prices = _prices(closes)
    if period < 2 or len(prices) < period + 1:
        return None
    returns = _returns(prices[-(period + 1):])
    if len(returns) != period:
        return None
    scale = math.sqrt(TRADING_DAYS_PER_YEAR) if annualize else 1.0
    return pstdev(returns) * scale * 100


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def _frame_rows(frame: Any) -> list[tuple[date, float, float | None]]:
    if frame is None or getattr(frame, "empty", True) or "Close" not in frame:
        return []
    rows = []
    for raw_date, row in frame.iterrows():
        day = _as_date(raw_date)
        close = _finite(row.get("Close"))
        volume = _finite(row.get("Volume"))
        if day is not None and close is not None and close > 0:
            rows.append((day, close, volume))
    return sorted(rows, key=lambda item: item[0])


@dataclass(frozen=True)
class IndicatorRow:
    date: date
    symbol: str
    close: float | None
    sma50: float | None
    sma200: float | None
    rsi14: float | None
    macd: float | None
    macd_signal: float | None
    volume_ratio: float | None
    beta: float | None
    drawdown_60d: float | None
    volatility_20d: float | None
    fwd_pe: float | None = None
    target_price: float | None = None

    def as_record(self) -> dict[str, Any]:
        return asdict(self)


def indicators_for_history(
    frame: Any,
    spy_frame: Any,
    as_of: date,
    *,
    symbol: str = "",
    fwd_pe: float | None = None,
    target_price: float | None = None,
) -> IndicatorRow | None:
    """Compute a row from observations on or before `as_of` only."""
    rows = [row for row in _frame_rows(frame) if row[0] <= as_of]
    if not rows:
        return None
    spy_rows = {day: close for day, close, _volume in _frame_rows(spy_frame) if day <= as_of}
    aligned_asset: list[float] = []
    aligned_spy: list[float] = []
    for day, close, _volume in rows:
        if day in spy_rows:
            aligned_asset.append(close)
            aligned_spy.append(spy_rows[day])
    closes = [row[1] for row in rows]
    volumes = [row[2] for row in rows]
    ratio = None
    if len(volumes) >= 21 and all(value is not None for value in volumes[-21:]):
        ratio = volume_ratio(volumes[-21:])
    latest = rows[-1]
    macd_value, macd_signal = macd(closes)
    return IndicatorRow(
        date=latest[0],
        symbol=symbol.upper(),
        close=latest[1],
        sma50=sum(closes[-50:]) / 50 if len(closes) >= 50 else None,
        sma200=sum(closes[-200:]) / 200 if len(closes) >= 200 else None,
        rsi14=rsi(closes),
        macd=macd_value,
        macd_signal=macd_signal,
        volume_ratio=ratio,
        beta=beta(aligned_asset, aligned_spy),
        drawdown_60d=max_drawdown(closes),
        volatility_20d=volatility(closes),
        fwd_pe=fwd_pe,
        target_price=target_price,
    )


def backfill_rows(
    frame: Any,
    spy_frame: Any,
    *,
    symbol: str,
    days: int = 60,
) -> list[IndicatorRow]:
    """Build trailing trading-day rows; each row uses only data through its date."""
    rows = _frame_rows(frame)
    dates = [row[0] for row in rows[-days:]]
    result = []
    for as_of in dates:
        row = indicators_for_history(frame, spy_frame, as_of, symbol=symbol)
        if row is not None:
            result.append(row)
    return result

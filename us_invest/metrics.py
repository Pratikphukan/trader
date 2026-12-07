"""Market and business metrics sourced from Yahoo Finance via yfinance.

Yahoo Finance is an unofficial data source. Missing or unavailable fields stay
None so reports can show the gap instead of treating it as zero.
"""
from __future__ import annotations

import json
import math
import os
import tempfile
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Iterable


@dataclass(frozen=True)
class PriceMetrics:
    symbol: str
    price: float | None = None
    day_change_pct: float | None = None
    week_change_pct: float | None = None
    moving_average_200: float | None = None
    high_52week: float | None = None
    error: str | None = None


@dataclass(frozen=True)
class BusinessMetrics:
    symbol: str
    forward_pe: float | None = None
    revenue_growth_pct: float | None = None
    profit_margin_pct: float | None = None
    debt_to_equity: float | None = None
    is_etf: bool = False


def _default_ticker(symbol: str) -> Any:
    try:
        import yfinance as yf
    except ImportError as exc:  # pragma: no cover - exercised in a missing-dependency environment
        raise RuntimeError(
            "yfinance is not installed. Run: python -m pip install -r requirements.txt"
        ) from exc
    return yf.Ticker(symbol)


def _finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def price_metrics_from_history(symbol: str, history: Any) -> PriceMetrics:
    """Derive price metrics from a yfinance daily history DataFrame."""
    try:
        if history is None or history.empty or "Close" not in history:
            return PriceMetrics(symbol=symbol)
        close = history["Close"].dropna()
        if close.empty:
            return PriceMetrics(symbol=symbol)

        latest = _finite_number(close.iloc[-1])
        if latest is None or latest <= 0:
            return PriceMetrics(symbol=symbol)
        previous = _finite_number(close.iloc[-2]) if len(close) >= 2 else None
        week_ago = _finite_number(close.iloc[-6]) if len(close) >= 6 else None
        day_change = (
            (latest / previous - 1) * 100 if previous is not None and previous > 0 else None
        )
        week_change = (
            (latest / week_ago - 1) * 100 if week_ago is not None and week_ago > 0 else None
        )
        moving_average = (
            _finite_number(close.iloc[-200:].mean()) if len(close) >= 200 else None
        )
        high_52week = None
        if "High" in history:
            high = history["High"].dropna()
            if not high.empty:
                high_52week = _finite_number(high.iloc[-252:].max())
        if high_52week is None:
            high_52week = _finite_number(close.iloc[-252:].max())

        return PriceMetrics(
            symbol=symbol,
            price=latest,
            day_change_pct=day_change,
            week_change_pct=week_change,
            moving_average_200=moving_average,
            high_52week=high_52week,
        )
    except Exception as exc:
        return PriceMetrics(symbol=symbol, error=str(exc)[:240])


def fetch_price_metrics(
    symbols: Iterable[str],
    *,
    ticker_factory: Callable[[str], Any] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, PriceMetrics]:
    """Fetch a year of daily data per symbol; isolate errors to each symbol."""
    factory = ticker_factory or _default_ticker
    results: dict[str, PriceMetrics] = {}
    for raw_symbol in sorted(set(symbols)):
        symbol = raw_symbol.upper()
        last_error: Exception | None = None
        history = None
        for attempt in range(2):
            try:
                history = factory(symbol).history(
                    period="1y", interval="1d", auto_adjust=False, timeout=15
                )
                last_error = None
                break
            except RuntimeError as exc:
                if str(exc).startswith("yfinance is not installed"):
                    raise
                last_error = exc
                if attempt == 0:
                    sleep(0.5)
            except Exception as exc:
                last_error = exc
                if attempt == 0:
                    sleep(0.5)
        if last_error is not None:
            results[symbol] = PriceMetrics(symbol=symbol, error=str(last_error)[:240])
        else:
            results[symbol] = price_metrics_from_history(symbol, history)
    return results


def _business_from_info(symbol: str, info: dict[str, Any]) -> BusinessMetrics:
    def number(key: str) -> float | None:
        return _finite_number(info.get(key))

    revenue_growth = number("revenueGrowth")
    profit_margin = number("profitMargins")
    return BusinessMetrics(
        symbol=symbol,
        forward_pe=number("forwardPE"),
        revenue_growth_pct=revenue_growth * 100 if revenue_growth is not None else None,
        profit_margin_pct=profit_margin * 100 if profit_margin is not None else None,
        debt_to_equity=number("debtToEquity"),
        is_etf=str(info.get("quoteType", "")).upper() == "ETF",
    )


def _read_cache(path: Path) -> tuple[datetime | None, dict[str, BusinessMetrics]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        fetched_at = datetime.fromisoformat(data["fetched_at"])
        if fetched_at.tzinfo is None:
            fetched_at = fetched_at.replace(tzinfo=timezone.utc)
        entries = {
            symbol: BusinessMetrics(**values)
            for symbol, values in data.get("symbols", {}).items()
        }
        return fetched_at, entries
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None, {}


def _write_cache(path: Path, fetched_at: datetime, values: dict[str, BusinessMetrics]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "fetched_at": fetched_at.astimezone(timezone.utc).isoformat(),
        "symbols": {key: asdict(value) for key, value in sorted(values.items())},
    }
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True)
            stream.write("\n")
        os.replace(tmp_name, path)
    finally:
        try:
            os.unlink(tmp_name)
        except FileNotFoundError:
            pass


def fetch_business_metrics(
    symbols: Iterable[str],
    cache_path: str | Path,
    *,
    now: datetime | None = None,
    ticker_factory: Callable[[str], Any] | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[dict[str, BusinessMetrics], datetime | None]:
    """Fetch slow fields at most once per 7 days, retaining public cached data."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    path = Path(cache_path)
    cached_at, cached = _read_cache(path)
    fresh = (
        cached_at is not None
        and timedelta(0) <= current - cached_at < timedelta(days=7)
    )
    requested = sorted({symbol.upper() for symbol in symbols})
    result = dict(cached) if fresh else {}
    to_fetch = [symbol for symbol in requested if symbol not in result]
    if not fresh:
        to_fetch = requested

    factory = ticker_factory or _default_ticker
    changed = not fresh
    for symbol in to_fetch:
        info: dict[str, Any] = {}
        for attempt in range(2):
            try:
                raw = factory(symbol).info
                info = raw if isinstance(raw, dict) else {}
                break
            except Exception:
                if attempt == 0:
                    sleep(0.5)
        result[symbol] = _business_from_info(symbol, info)
        changed = True

    if changed:
        if not fresh or cached_at is None:
            cached_at = current
        _write_cache(path, cached_at, result)
    return {symbol: result[symbol] for symbol in requested}, cached_at

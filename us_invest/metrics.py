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
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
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
    as_of: date | None = None
    error: str | None = None
    day_change: float | None = None
    moving_average_50: float | None = None
    price_history: Any | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class EarningsSurprise:
    date: date
    eps_estimate: float | None
    reported_eps: float | None
    surprise_pct: float | None


@dataclass(frozen=True)
class BusinessMetrics:
    symbol: str
    forward_pe: float | None = None
    revenue_growth_pct: float | None = None
    profit_margin_pct: float | None = None
    debt_to_equity: float | None = None
    is_etf: bool = False
    top_holdings: dict[str, float] | None = None
    next_earnings_date: date | None = None
    analyst_target_price: float | None = None
    earnings_surprises: tuple[EarningsSurprise, ...] | None = None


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
        day_change_abs = latest - previous if previous is not None else None
        week_change = (
            (latest / week_ago - 1) * 100 if week_ago is not None and week_ago > 0 else None
        )
        moving_average_50 = (
            _finite_number(close.iloc[-50:].mean()) if len(close) >= 50 else None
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

        history_columns = [column for column in ("Close", "Volume") if column in history]
        price_history = history.loc[:, history_columns].copy()

        raw_as_of = history.index[-1]
        if hasattr(raw_as_of, "date"):
            as_of = raw_as_of.date()
        else:
            try:
                as_of = date.fromisoformat(str(raw_as_of)[:10])
            except ValueError:
                as_of = None
        return PriceMetrics(
            symbol=symbol,
            price=latest,
            day_change=day_change_abs,
            day_change_pct=day_change,
            week_change_pct=week_change,
            moving_average_50=moving_average_50,
            moving_average_200=moving_average,
            high_52week=high_52week,
            as_of=as_of,
            price_history=price_history,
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
        analyst_target_price=number("targetMeanPrice"),
    )


def parse_top_holdings(frame: Any) -> dict[str, float] | None:
    """Convert yfinance fund holdings rows to ticker -> percent weight."""
    if frame is None or getattr(frame, "empty", True):
        return None
    parsed: dict[str, float] = {}
    for _, row in frame.iterrows():
        raw_symbol = row.get("symbol")
        if not raw_symbol and isinstance(row.name, str):
            raw_symbol = row.name
        symbol = str(raw_symbol or "").strip().upper()
        # yfinance exposes this as "Holding Percent" in funds_data.top_holdings.
        # Keep the camelCase spelling as a compatibility fallback for older
        # yfinance versions and lightweight provider adapters.
        weight = _finite_number(row.get("Holding Percent"))
        if weight is None:
            weight = _finite_number(row.get("holdingPercent"))
        if symbol and weight is not None and weight > 0:
            # Yahoo's fund holdings feed reports fractions (for example 0.08).
            parsed[symbol] = weight * 100
    return parsed or None


def parse_next_earnings_date(calendar: Any, *, today: date | None = None) -> date | None:
    """Accept Yahoo calendar's dict, list or DataFrame-like shape, skipping past dates."""
    values: list[Any] = []
    if isinstance(calendar, dict):
        for key in ("Earnings Date", "EarningsDate"):
            raw = calendar.get(key)
            if isinstance(raw, (list, tuple)):
                values.extend(raw)
            elif raw is not None:
                values.append(raw)
    elif calendar is not None:
        try:
            index = getattr(calendar, "index", [])
            if "Earnings Date" in index:
                raw = calendar.loc["Earnings Date"]
                values.extend(list(raw) if hasattr(raw, "__iter__") and not isinstance(raw, str) else [raw])
        except Exception:
            return None
    cutoff = today or date.today()
    candidates: list[date] = []
    for value in values:
        if hasattr(value, "date"):
            candidate = value.date()
        else:
            try:
                candidate = date.fromisoformat(str(value)[:10])
            except ValueError:
                continue
        if candidate >= cutoff:
            candidates.append(candidate)
    return min(candidates) if candidates else None


def parse_earnings_surprises(frame: Any, *, limit: int = 4) -> tuple[EarningsSurprise, ...] | None:
    """Parse yfinance earnings-date rows into the latest reported EPS surprises."""
    if frame is None or getattr(frame, "empty", True):
        return None
    parsed: list[EarningsSurprise] = []
    for raw_date, row in frame.iterrows():
        try:
            report_date = raw_date.date() if hasattr(raw_date, "date") else date.fromisoformat(str(raw_date)[:10])
        except (TypeError, ValueError):
            continue
        estimate = _finite_number(row.get("EPS Estimate", row.get("epsEstimate")))
        actual = _finite_number(row.get("Reported EPS", row.get("epsActual")))
        surprise = _finite_number(
            row.get("Surprise(%)", row.get("Surprise (%)", row.get("surprisePercent")))
        )
        # Exclude upcoming rows that only contain an estimate; they are not
        # historical surprises yet.
        if actual is None:
            continue
        parsed.append(EarningsSurprise(report_date, estimate, actual, surprise))
    parsed.sort(key=lambda item: item.date, reverse=True)
    return tuple(parsed[:limit]) or None


def _optional_business_data(
    ticker: Any, *, today: date | None = None
) -> tuple[dict[str, float] | None, date | None]:
    """Read best-effort ETF holdings and the next upcoming earnings date."""
    top_holdings: dict[str, float] | None = None
    earnings_date: date | None = None
    try:
        top_holdings = parse_top_holdings(ticker.funds_data.top_holdings)
    except Exception:
        pass
    try:
        earnings_date = parse_next_earnings_date(ticker.calendar, today=today)
    except Exception:
        pass
    return top_holdings, earnings_date


def _optional_earnings_surprises(ticker: Any) -> tuple[EarningsSurprise, ...] | None:
    """Read the latest reported EPS surprises, if Yahoo provides them."""
    try:
        # yfinance offset=1 starts at the most recent reported EPS, skipping
        # the upcoming estimate row returned by the default offset.
        return parse_earnings_surprises(ticker.get_earnings_dates(limit=4, offset=1))
    except Exception:
        return None


def _read_cache(path: Path) -> tuple[datetime | None, dict[str, BusinessMetrics]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        # Bump this whenever the business-metric fields or their interpretation
        # changes so older caches do not hide newly supported ETF/earnings data.
        if data.get("schema_version") != 3:
            return None, {}
        fetched_at = datetime.fromisoformat(data["fetched_at"])
        if fetched_at.tzinfo is None:
            fetched_at = fetched_at.replace(tzinfo=timezone.utc)
        entries = {}
        for symbol, values in data.get("symbols", {}).items():
            values = dict(values)
            raw_date = values.get("next_earnings_date")
            if isinstance(raw_date, str):
                try:
                    values["next_earnings_date"] = date.fromisoformat(raw_date)
                except ValueError:
                    values["next_earnings_date"] = None
            raw_surprises = values.get("earnings_surprises")
            if raw_surprises is not None:
                values["earnings_surprises"] = tuple(
                    EarningsSurprise(
                        date=date.fromisoformat(item["date"]),
                        eps_estimate=item.get("eps_estimate"),
                        reported_eps=item.get("reported_eps"),
                        surprise_pct=item.get("surprise_pct"),
                    )
                    for item in raw_surprises
                )
            entries[symbol] = BusinessMetrics(**values)
        return fetched_at, entries
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None, {}


def _write_cache(path: Path, fetched_at: datetime, values: dict[str, BusinessMetrics]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = {}
    for key, value in sorted(values.items()):
        row = asdict(value)
        if row.get("next_earnings_date") is not None:
            row["next_earnings_date"] = row["next_earnings_date"].isoformat()
        if row.get("earnings_surprises") is not None:
            row["earnings_surprises"] = [
                {**item, "date": item["date"].isoformat()}
                for item in row["earnings_surprises"]
            ]
        serialized[key] = row
    payload = {
        "schema_version": 3,
        "fetched_at": fetched_at.astimezone(timezone.utc).isoformat(),
        "symbols": serialized,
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
        ticker: Any = None
        for attempt in range(2):
            try:
                ticker = factory(symbol)
                raw = ticker.info
                info = raw if isinstance(raw, dict) else {}
                break
            except Exception:
                if attempt == 0:
                    sleep(0.5)
        metric = _business_from_info(symbol, info)
        if ticker is not None:
            holdings, earnings = _optional_business_data(ticker, today=current.date())
            earnings_surprises = _optional_earnings_surprises(ticker)
            metric = BusinessMetrics(
                **{
                    **asdict(metric),
                    "top_holdings": holdings,
                    "next_earnings_date": earnings,
                    "earnings_surprises": earnings_surprises,
                }
            )
        result[symbol] = metric
        changed = True

    if changed:
        if not fresh or cached_at is None:
            cached_at = current
        _write_cache(path, cached_at, result)
    return {symbol: result[symbol] for symbol in requested}, cached_at

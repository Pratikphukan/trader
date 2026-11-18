"""Historical candle data for backtesting and indicator warm-up.

Two providers:
- GrowwHistoricalProvider: pulls real candles from the Groww API.
  Retention per Groww docs:
    1min: 3mo history, 7d/request          1hr: 3mo history, 150d/request
    5min: 3mo history, 15d/request         4hr: 3mo history, 365d/request
    10min: 3mo history, 30d/request        1d:  ~3yr history, 1080d/request
                                           1wk: full history, no limit
  Rate limit: historical falls under "Live Data" type → 10 req/sec, 300/min.
- SyntheticHistoricalProvider: deterministic random-walk prices, used in
  tests and when you want to run the backtest without API credentials.
"""
from __future__ import annotations

import logging
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

log = logging.getLogger(__name__)


@dataclass
class Candle:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int


class HistoricalDataProvider(ABC):
    @abstractmethod
    def get_candles(
        self,
        symbol: str,
        interval: str = "1d",
        days: int = 90,
    ) -> pd.DataFrame:
        """Return a DataFrame indexed by timestamp with columns: open, high, low, close, volume."""


class SyntheticHistoricalProvider(HistoricalDataProvider):
    """Deterministic synthetic price walk — for tests + offline backtests.

    Different symbols get different RNG seeds so they don't move in lockstep.
    """

    def __init__(self, base_price: float = 1000.0, daily_vol: float = 0.012, drift: float = 0.0003):
        self.base_price = base_price
        self.daily_vol = daily_vol
        self.drift = drift

    def get_candles(self, symbol: str, interval: str = "1d", days: int = 90) -> pd.DataFrame:
        rng = np.random.default_rng(seed=abs(hash(symbol)) % (2**32))
        n = days
        returns = rng.normal(self.drift, self.daily_vol, size=n)
        closes = self.base_price * np.cumprod(1 + returns)
        # Build OHLCV that respects basic invariants (high >= open/close >= low).
        opens = np.concatenate(([self.base_price], closes[:-1]))
        intraday_range = np.abs(rng.normal(0, self.daily_vol, size=n)) * closes
        highs = np.maximum(opens, closes) + intraday_range / 2
        lows = np.minimum(opens, closes) - intraday_range / 2
        volumes = rng.integers(50_000, 5_000_000, size=n)

        end = datetime.now(timezone.utc).replace(hour=15, minute=30, second=0, microsecond=0, tzinfo=None)
        idx = pd.date_range(end=end, periods=n, freq="B")  # business days
        return pd.DataFrame(
            {"open": opens, "high": highs, "low": lows, "close": closes, "volume": volumes},
            index=idx,
        )


class GrowwHistoricalProvider(HistoricalDataProvider):
    """Fetches candles from Groww's historical data endpoint.

    Note: the Groww docs cap historical to ~3 months. For longer backtests use
    SyntheticHistoricalProvider or layer in a separate data source (e.g. NSE
    bhavcopy archives).
    """

    # Groww caps historical (Live Data type) at 10 req/sec AND 300 req/min. We
    # throttle to 5/sec because 5/sec == 300/min exactly matches the per-minute
    # budget — so even long bulk runs (e.g. screening 100+ symbols) won't trip
    # the per-minute ceiling. It also leaves headroom under the 10/sec cap for
    # other live-data calls happening in parallel.
    _MIN_INTERVAL_S = 1.0 / 5.0
    _MAX_RETRIES = 4
    _BACKOFF_BASE_S = 1.0

    def __init__(self, client=None) -> None:
        from growwapi import GrowwAPI  # type: ignore
        if client is None:
            from trader.groww_auth import get_groww_client
            client = get_groww_client()
        self._client = client
        self._sdk = GrowwAPI
        self._rate_lock = threading.Lock()
        self._last_call_ts = 0.0

    def _throttle(self) -> None:
        """Block until at least _MIN_INTERVAL_S has elapsed since the last call."""
        with self._rate_lock:
            now = time.monotonic()
            wait = self._MIN_INTERVAL_S - (now - self._last_call_ts)
            if wait > 0:
                time.sleep(wait)
            self._last_call_ts = time.monotonic()

    # Maps our config's human-friendly interval string → the Groww SDK constant
    # accepted by get_historical_candles(candle_interval=...).
    _INTERVAL_MAP: dict[str, str] = {
        "1m": "1minute", "2m": "2minute", "3m": "3minute", "5m": "5minute",
        "10m": "10minute", "15m": "15minute", "30m": "30minute",
        "1h": "1hour", "60m": "1hour", "4h": "4hour",
        "1d": "1day", "d": "1day", "daily": "1day",
        "1w": "1week", "weekly": "1week",
        "1mo": "1month", "monthly": "1month",
    }

    # Max days per single request, by config-side interval key. Values are set
    # below what Groww enforces (observed live, not just docs) to leave margin
    # for clock skew. Long ranges are split into chunks transparently.
    _MAX_DAYS_PER_REQUEST: dict[str, int] = {
        "1m": 5, "2m": 5, "3m": 7, "5m": 10,
        "10m": 20, "15m": 25, "30m": 60,
        "1h": 100, "60m": 100, "4h": 300,
        "1d": 150, "d": 150, "daily": 150,         # Live API enforces 180; we use 150.
        "1w": 365, "weekly": 365,
        "1mo": 730, "monthly": 730,
    }

    def get_candles(self, symbol: str, interval: str = "1d", days: int = 90) -> pd.DataFrame:
        if interval not in self._INTERVAL_MAP:
            raise ValueError(
                f"Unsupported interval {interval!r}. "
                f"Valid: {sorted(self._INTERVAL_MAP)}"
            )
        candle_interval = self._INTERVAL_MAP[interval]
        chunk_days = self._MAX_DAYS_PER_REQUEST[interval]
        fmt = "%Y-%m-%d %H:%M:%S"
        # The new SDK requires the exchange-prefixed groww_symbol form.
        groww_symbol = symbol if "-" in symbol else f"NSE-{symbol}"

        end = datetime.now(timezone.utc).replace(tzinfo=None)
        start = end - timedelta(days=days)

        # Walk the window in chunks of `chunk_days`, each within Groww's per-request cap.
        all_rows: list = []
        chunk_start = start
        while chunk_start < end:
            chunk_end = min(chunk_start + timedelta(days=chunk_days), end)
            raw = self._call_with_retry(
                groww_symbol=groww_symbol,
                start=chunk_start.strftime(fmt),
                end=chunk_end.strftime(fmt),
                candle_interval=candle_interval,
                symbol=symbol,
            )
            if raw is not None:
                candles = raw.get("candles") if isinstance(raw, dict) else raw
                if candles:
                    all_rows.extend(candles)
            chunk_start = chunk_end

        if not all_rows:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
        return self._normalize({"candles": all_rows})

    def _call_with_retry(self, *, groww_symbol: str, start: str, end: str,
                         candle_interval: str, symbol: str):
        """Throttled call with exponential backoff on rate-limit errors."""
        for attempt in range(self._MAX_RETRIES):
            self._throttle()
            try:
                return self._client.get_historical_candles(
                    exchange=self._sdk.EXCHANGE_NSE,
                    segment=self._sdk.SEGMENT_CASH,
                    groww_symbol=groww_symbol,
                    start_time=start,
                    end_time=end,
                    candle_interval=candle_interval,
                )
            except Exception as e:
                msg = str(e).lower()
                is_rate_limit = "rate limit" in msg or "too many" in msg or "429" in msg
                if is_rate_limit and attempt + 1 < self._MAX_RETRIES:
                    backoff = self._BACKOFF_BASE_S * (2 ** attempt)
                    log.warning("Rate-limited on %s (attempt %d/%d) — sleeping %.1fs",
                                symbol, attempt + 1, self._MAX_RETRIES, backoff)
                    time.sleep(backoff)
                    continue
                log.error("Historical fetch failed for %s: %s", symbol, e)
                return None
        return None

    @staticmethod
    def _normalize(raw) -> pd.DataFrame:
        """Groww's candle rows are [ts, open, high, low, close, volume, oi?].
        - Older API: 6 cols, ts = epoch seconds.
        - Newer API (get_historical_candles): 7 cols including OI, ts = ISO string.
        We only need the first 6.
        """
        candles = raw.get("candles") if isinstance(raw, dict) else raw
        if not candles:
            return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])

        trimmed = [row[:6] for row in candles]
        df = pd.DataFrame(trimmed, columns=["timestamp", "open", "high", "low", "close", "volume"])

        sample = df["timestamp"].iloc[0]
        if isinstance(sample, (int, float)):
            # Heuristic: ms timestamps are ~1.7e12 right now, seconds ~1.7e9.
            unit = "ms" if sample > 1e11 else "s"
            df["timestamp"] = pd.to_datetime(df["timestamp"], unit=unit, errors="coerce")
        else:
            df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")

        df = df.dropna(subset=["timestamp"]).set_index("timestamp").sort_index()
        # Paginated requests can produce duplicate boundary candles — drop them.
        df = df[~df.index.duplicated(keep="first")]

        # Coerce to numeric defensively: Groww returns null/garbage in some
        # fields (e.g. daily candles currently come back with open=None, and thin
        # sessions can have a null volume).
        for col in ("open", "high", "low", "close", "volume"):
            df[col] = pd.to_numeric(df[col], errors="coerce")
        # Only `close` is essential — a candle with no close is unusable, so drop
        # it. Missing open/high/low are backfilled from close (so a null `open`,
        # which Groww now sends on every daily candle, doesn't wipe the row).
        # Missing volume becomes 0 so the int cast can't blow up.
        df = df.dropna(subset=["close"])
        for col in ("open", "high", "low"):
            df[col] = df[col].fillna(df["close"])
        df["volume"] = df["volume"].fillna(0)
        return df.astype({"open": float, "high": float, "low": float, "close": float, "volume": int})

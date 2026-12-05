"""Massive REST adapter for the broad US equities universe and EOD bars.

The returned ticker catalog is a US-market-wide universe. It is not a Groww
catalog and must not be described as one without a Groww-provided membership
list.
"""

from __future__ import annotations

import os
import time
from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests
from dotenv import load_dotenv

from trader.us_tracker.models import CatalogEntry, DailyBar


API_ROOT = "https://api.massive.com"
CATALOG_SOURCE = "Massive US stocks reference API; Groww membership unverified"
QUOTE_SOURCE = "Massive grouped US stocks daily bars"
load_dotenv()


class MassiveAPIError(RuntimeError):
    """Raised when Massive returns an unsuccessful or malformed response."""


class MassiveProvider:
    def __init__(
        self,
        api_key: str | None = None,
        *,
        session: requests.Session | None = None,
        min_request_interval: float | None = None,
    ) -> None:
        self.api_key = api_key or os.getenv("MASSIVE_API_KEY", "")
        if not self.api_key:
            raise ValueError("Set MASSIVE_API_KEY to use the Massive market-data provider.")
        self.session = session or requests.Session()
        # Massive's free Stocks Basic plan currently allows 5 calls/minute.
        self.min_request_interval = (
            min_request_interval
            if min_request_interval is not None
            else float(os.getenv("MASSIVE_MIN_REQUEST_INTERVAL", "12"))
        )
        self._last_request_at = 0.0

    def _get_json(self, url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        wait = self.min_request_interval - (time.monotonic() - self._last_request_at)
        if wait > 0:
            time.sleep(wait)

        query = dict(params or {})
        query["apiKey"] = self.api_key
        try:
            response = self.session.get(url, params=query, timeout=45)
            self._last_request_at = time.monotonic()
            if response.status_code == 429:
                retry_after = response.headers.get("Retry-After")
                delay = float(retry_after) if retry_after and retry_after.isdigit() else 60.0
                time.sleep(delay)
                response = self.session.get(url, params=query, timeout=45)
                self._last_request_at = time.monotonic()
            if response.status_code >= 400:
                # Avoid printing response.request.url: it contains the API key.
                raise MassiveAPIError(
                    f"Massive request failed with HTTP {response.status_code}. "
                    "Check the API key, plan access, and provider status."
                )
            payload = response.json()
        except requests.RequestException as exc:
            raise MassiveAPIError(f"Massive request failed: {exc.__class__.__name__}.") from exc
        except ValueError as exc:
            raise MassiveAPIError("Massive returned invalid JSON.") from exc

        if not isinstance(payload, dict):
            raise MassiveAPIError("Massive returned an unexpected response shape.")
        if payload.get("status") not in (None, "OK", "DELAYED"):
            raise MassiveAPIError(f"Massive returned status {payload.get('status')!r}.")
        return payload

    def _add_api_key(self, next_url: str) -> str:
        parts = urlsplit(next_url)
        if parts.scheme != "https" or parts.hostname != "api.massive.com":
            raise MassiveAPIError("Massive returned an unexpected pagination URL.")
        # _get_json supplies the key as a request parameter. Remove it from
        # provider-provided pagination URLs to avoid sending it twice.
        query = [
            (key, value)
            for key, value in parse_qsl(parts.query, keep_blank_values=True)
            if key != "apiKey"
        ]
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))

    def fetch_catalog(self) -> list[CatalogEntry]:
        """Fetch all active US stock-market tickers, following every page."""
        url = f"{API_ROOT}/v3/reference/tickers"
        params: dict[str, Any] | None = {
            "market": "stocks",
            "locale": "us",
            "active": "true",
            "limit": 1000,
            "sort": "ticker",
            "order": "asc",
        }
        refreshed_at = datetime.now(timezone.utc)
        entries: dict[str, CatalogEntry] = {}
        seen_pages: set[str] = set()
        while url:
            if url in seen_pages or len(seen_pages) >= 100:
                raise MassiveAPIError("Massive catalog pagination did not complete safely.")
            seen_pages.add(url)
            payload = self._get_json(url, params)
            params = None
            for item in payload.get("results", []):
                symbol = str(item.get("ticker", "")).strip()
                if not symbol:
                    continue
                entries[symbol] = CatalogEntry(
                    symbol=symbol,
                    name=str(item.get("name") or ""),
                    exchange=item.get("primary_exchange"),
                    asset_type=item.get("type"),
                    source=CATALOG_SOURCE,
                    refreshed_at=refreshed_at,
                )
            next_url = payload.get("next_url")
            url = self._add_api_key(next_url) if next_url else ""
        return sorted(entries.values(), key=lambda entry: entry.symbol)

    def fetch_daily_bars(
        self, session_date: date, *, adjusted: bool = False
    ) -> list[DailyBar]:
        """Fetch grouped EOD bars for all US stocks for one session date."""
        url = (
            f"{API_ROOT}/v2/aggs/grouped/locale/us/market/stocks/"
            f"{session_date.isoformat()}"
        )
        # The tracker defaults to exchange-reported prices. Research callers
        # may request split-adjusted history for long-window comparisons.
        payload = self._get_json(url, {"adjusted": str(adjusted).lower()})
        retrieved_at = datetime.now(timezone.utc)
        bars: list[DailyBar] = []
        for item in payload.get("results", []):
            symbol = str(item.get("T") or "").strip()
            if not symbol:
                continue
            timestamp = item.get("t")
            source_timestamp = (
                datetime.fromtimestamp(float(timestamp) / 1000, tz=timezone.utc)
                if timestamp is not None
                else None
            )
            bars.append(
                DailyBar(
                    symbol=symbol,
                    session_date=session_date,
                    open=_float_or_none(item.get("o")),
                    high=_float_or_none(item.get("h")),
                    low=_float_or_none(item.get("l")),
                    close=_float_or_none(item.get("c")),
                    currency="USD",
                    volume=_float_or_none(item.get("v")),
                    vwap=_float_or_none(item.get("vw")),
                    source_timestamp=source_timestamp,
                    retrieved_at=retrieved_at,
                    source=QUOTE_SOURCE,
                )
            )
        return bars


def _float_or_none(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


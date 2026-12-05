"""Normalized records used by the US market tracker."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class CatalogEntry:
    symbol: str
    name: str
    exchange: str | None
    asset_type: str | None
    source: str
    refreshed_at: datetime
    # Massive's US-wide catalog is not an authoritative Groww catalog.
    groww_membership: str = "unknown"


@dataclass(frozen=True)
class DailyBar:
    symbol: str
    session_date: date
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    currency: str
    volume: float | None
    vwap: float | None
    source_timestamp: datetime | None
    retrieved_at: datetime
    source: str
    status: str = "available"
    daily_change_pct: float | None = None


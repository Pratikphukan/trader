"""NSE market-hours gate.

The bot must only act on signals while the market is actually open. Outside
hours, prices are stale and orders would queue unpredictably. This module
answers one question: "is the NSE equity market open at this instant?"

Session (IST):
  - Trading days: Monday–Friday
  - Continuous session: 09:15:00 → 15:30:00
  - (Pre-open 09:00–09:15 is excluded; we don't place orders in the auction.)

Holidays: NSE publishes a trading-holiday list each year. The 2026 list below
must be refreshed annually — it's the one piece of this file that goes stale.
Source: NSE trading-holiday circular. VERIFY against the official list before
relying on it for live trading.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

# IST is UTC+5:30 with no daylight saving.
IST = timezone(timedelta(hours=5, minutes=30))

SESSION_START = time(9, 15)
SESSION_END = time(15, 30)

# NSE equity trading holidays 2026 (full-day closures). REFRESH ANNUALLY.
# This is a best-effort list; confirm against the official NSE circular.
NSE_HOLIDAYS_2026: frozenset[date] = frozenset({
    date(2026, 1, 26),   # Republic Day
    date(2026, 2, 16),   # Mahashivratri
    date(2026, 3, 3),    # Holi
    date(2026, 3, 21),   # Id-ul-Fitr (Ramadan Eid)
    date(2026, 3, 26),   # Ram Navami
    date(2026, 4, 1),    # Mahavir Jayanti
    date(2026, 4, 3),    # Good Friday
    date(2026, 4, 14),   # Dr. Ambedkar Jayanti
    date(2026, 5, 1),    # Maharashtra Day
    date(2026, 5, 27),   # Bakri Id (approx)
    date(2026, 8, 15),   # Independence Day
    date(2026, 9, 14),   # Ganesh Chaturthi (approx)
    date(2026, 10, 2),   # Gandhi Jayanti
    date(2026, 10, 20),  # Dussehra (approx)
    date(2026, 11, 9),   # Diwali / Laxmi Pujan (approx; Muhurat session separate)
    date(2026, 11, 10),  # Diwali Balipratipada (approx)
    date(2026, 11, 24),  # Guru Nanak Jayanti (approx)
    date(2026, 12, 25),  # Christmas
})


def now_ist() -> datetime:
    return datetime.now(IST)


def is_trading_day(d: date) -> bool:
    if d.weekday() >= 5:  # 5 = Saturday, 6 = Sunday
        return False
    return d not in NSE_HOLIDAYS_2026


def is_market_open(at: datetime | None = None) -> bool:
    """True if the NSE continuous equity session is open at `at` (default: now IST)."""
    at = at.astimezone(IST) if at is not None else now_ist()
    if not is_trading_day(at.date()):
        return False
    return SESSION_START <= at.time() <= SESSION_END


def seconds_until_open(at: datetime | None = None) -> float:
    """Seconds until the next session open. 0 if currently open."""
    at = at.astimezone(IST) if at is not None else now_ist()
    if is_market_open(at):
        return 0.0
    # Walk forward day by day until we find the next trading day's open that
    # is strictly after `at`.
    for day_offset in range(15):
        d = at.date() + timedelta(days=day_offset)
        if not is_trading_day(d):
            continue
        open_dt = datetime.combine(d, SESSION_START, tzinfo=IST)
        if open_dt > at:
            return (open_dt - at).total_seconds()
    return -1.0  # no trading day found within 15 days (should never happen)


def session_ended_for_day(at: datetime | None = None) -> bool:
    """True if there is no more trading today.

    That means either it's not a trading day at all (weekend/holiday), or the
    continuous session has already closed (after 15:30 IST). Used by the engine's
    --until-close mode to decide when to shut down for a daily-scheduled restart.
    Note: returns False before the open on a trading day (the session is still
    ahead, not ended).
    """
    at = at.astimezone(IST) if at is not None else now_ist()
    if not is_trading_day(at.date()):
        return True
    return at.time() > SESSION_END


def session_status(at: datetime | None = None) -> str:
    """Human-readable one-liner for logs."""
    at = at.astimezone(IST) if at is not None else now_ist()
    if is_market_open(at):
        return f"OPEN (IST {at:%Y-%m-%d %H:%M:%S})"
    if not is_trading_day(at.date()):
        reason = "weekend" if at.weekday() >= 5 else "holiday"
        return f"CLOSED — {reason} (IST {at:%Y-%m-%d %H:%M:%S})"
    if at.time() < SESSION_START:
        return f"CLOSED — pre-market (opens 09:15 IST, now {at:%H:%M:%S})"
    return f"CLOSED — after hours (closed 15:30 IST, now {at:%H:%M:%S})"

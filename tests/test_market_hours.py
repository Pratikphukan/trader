"""Market-hours gate tests."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from trader.market_hours import (
    IST,
    is_market_open,
    is_trading_day,
    seconds_until_open,
    session_ended_for_day,
)


def _ist(y, mo, d, h, mi):
    return datetime(y, mo, d, h, mi, tzinfo=IST)


def test_weekend_is_closed():
    # 2026-05-30 is a Saturday, 2026-05-31 a Sunday.
    assert not is_market_open(_ist(2026, 5, 30, 11, 0))
    assert not is_market_open(_ist(2026, 5, 31, 11, 0))


def test_weekday_session_window():
    # Friday 2026-05-29.
    assert not is_market_open(_ist(2026, 5, 29, 9, 0))    # pre-open
    assert is_market_open(_ist(2026, 5, 29, 9, 15))       # open bell
    assert is_market_open(_ist(2026, 5, 29, 12, 0))       # midday
    assert is_market_open(_ist(2026, 5, 29, 15, 30))      # close bell
    assert not is_market_open(_ist(2026, 5, 29, 15, 31))  # after hours


def test_holiday_is_closed():
    # 2026-08-15 Independence Day (a Saturday too, but holiday regardless).
    assert not is_trading_day(datetime(2026, 8, 15).date())
    # 2026-01-26 Republic Day (a Monday).
    assert not is_trading_day(datetime(2026, 1, 26).date())
    assert not is_market_open(_ist(2026, 1, 26, 11, 0))


def test_seconds_until_open_zero_when_open():
    assert seconds_until_open(_ist(2026, 5, 29, 12, 0)) == 0.0


def test_seconds_until_open_skips_weekend():
    # Friday after close → next open is Monday 2026-06-01 09:15.
    fri_evening = _ist(2026, 5, 29, 16, 0)
    secs = seconds_until_open(fri_evening)
    expected = (_ist(2026, 6, 1, 9, 15) - fri_evening).total_seconds()
    assert abs(secs - expected) < 1.0


def test_session_ended_for_day():
    # Friday 2026-05-29: before open the session is still ahead (not ended).
    assert not session_ended_for_day(_ist(2026, 5, 29, 9, 0))
    assert not session_ended_for_day(_ist(2026, 5, 29, 12, 0))   # mid-session
    assert not session_ended_for_day(_ist(2026, 5, 29, 15, 30))  # close bell
    assert session_ended_for_day(_ist(2026, 5, 29, 15, 31))      # after close
    # Weekend / holiday: nothing to trade all day.
    assert session_ended_for_day(_ist(2026, 5, 30, 11, 0))       # Saturday
    assert session_ended_for_day(_ist(2026, 1, 26, 11, 0))       # Republic Day

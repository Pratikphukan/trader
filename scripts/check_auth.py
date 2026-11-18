"""Diagnostic — verifies your Groww credentials work end-to-end.

Run with:
    python -m scripts.check_auth

Reports which auth mode it used and pings 3 endpoints (cheap ones) to confirm
the token has the access scope you expect.
"""
from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone

import config.settings  # noqa: F401 — loads .env
from trader.groww_auth import GrowwAuthError, get_groww_client


def main() -> int:
    print("Resolving Groww credentials...")
    try:
        groww = get_groww_client()
    except GrowwAuthError as e:
        print(f"FAIL — {e}")
        return 1
    print("  authenticated ✓")

    checks = [
        ("get_holdings_for_user", lambda: groww.get_holdings_for_user(timeout=5)),
        ("get_order_list", lambda: groww.get_order_list(timeout=5)),
        (
            "get_quote(RELIANCE)",
            lambda: groww.get_quote(
                exchange=groww.EXCHANGE_NSE,
                segment=groww.SEGMENT_CASH,
                trading_symbol="RELIANCE",
            ),
        ),
        (
            "historical RELIANCE 5m last 1d",
            lambda: groww.get_historical_candles(
                exchange=groww.EXCHANGE_NSE,
                segment=groww.SEGMENT_CASH,
                groww_symbol="NSE-RELIANCE",
                start_time=(datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S"),
                end_time=datetime.now(timezone.utc).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S"),
                candle_interval=groww.CANDLE_INTERVAL_MIN_5,
            ),
        ),
    ]

    failures = 0
    for name, fn in checks:
        try:
            result = fn()
            preview = str(result)[:120].replace("\n", " ")
            print(f"  {name:40s} ✓ → {preview}")
        except Exception as e:
            failures += 1
            print(f"  {name:40s} ✗ {e!r}")

    print()
    if failures == 0:
        print("All checks passed. You're cleared to backtest and paper trade.")
        return 0
    print(f"{failures} check(s) failed.")
    print("If all four failed with 'Access forbidden': click 'Approve' on the")
    print("Groww Cloud Console (daily-approval flow), or switch to TOTP.")
    print("If only the historical check failed: your subscription tier may not")
    print("include historical data — confirm on https://groww.in/trade-api.")
    return 2


if __name__ == "__main__":
    sys.exit(main())

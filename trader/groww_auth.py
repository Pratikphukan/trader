"""Centralized Groww API authentication.

Groww supports three auth modes; the SDK call `GrowwAPI(token)` always wants
an **access token**, not an API key. The mapping from your credentials to an
access token depends on which mode you chose on the Groww Cloud Console:

  1. Direct Access Token (simplest)
     - Generate the access token in the UI, paste it as GROWW_ACCESS_TOKEN.
     - No exchange needed. The token is long-lived.

  2. TOTP Flow (recommended for always-on bots)
     - Generate "TOTP token" + TOTP secret in the UI.
     - Put the TOTP token in GROWW_API_KEY and the secret in GROWW_TOTP_SECRET.
     - Access token is regenerated every call via pyotp. **No daily approval.**

  3. API Key + Secret Flow (requires daily approval)
     - Generate "API Key" + "API Secret" in the UI.
     - Put them in GROWW_API_KEY and GROWW_API_SECRET.
     - You must click "Approve" on the Groww console once per day, otherwise
       every request returns "Access forbidden for this request."

This helper auto-detects which mode you're using based on the env vars set
and returns an authenticated GrowwAPI client. Use it everywhere instead of
constructing GrowwAPI directly.
"""
from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from growwapi import GrowwAPI  # noqa: F401

log = logging.getLogger(__name__)


class GrowwAuthError(RuntimeError):
    """Raised when Groww credentials are missing or rejected."""


def get_groww_client():
    """Return an authenticated GrowwAPI client.

    Detection order (first match wins):
      1. GROWW_ACCESS_TOKEN  → use directly.
      2. GROWW_API_KEY + GROWW_TOTP_SECRET → TOTP flow (no daily approval).
      3. GROWW_API_KEY + GROWW_API_SECRET  → key+secret flow (daily approval!).
    """
    try:
        from growwapi import GrowwAPI
    except ImportError as e:
        raise GrowwAuthError(
            "growwapi is not installed. Run `pip install growwapi`."
        ) from e

    access_token = os.getenv("GROWW_ACCESS_TOKEN", "").strip()
    api_key = os.getenv("GROWW_API_KEY", "").strip()
    api_secret = os.getenv("GROWW_API_SECRET", "").strip()
    totp_secret = os.getenv("GROWW_TOTP_SECRET", "").strip()

    # Strip common placeholder values that people leave in .env by accident.
    placeholders = {"", "your_groww_api_key_here", "your_groww_api_secret_here",
                    "your_totp_secret_here", "your_access_token_here"}
    if access_token in placeholders: access_token = ""
    if api_key in placeholders: api_key = ""
    if api_secret in placeholders: api_secret = ""
    if totp_secret in placeholders: totp_secret = ""

    if access_token:
        log.info("Groww auth: using GROWW_ACCESS_TOKEN directly.")
        return GrowwAPI(access_token)

    if api_key and totp_secret:
        log.info("Groww auth: TOTP flow.")
        try:
            import pyotp
        except ImportError as e:
            raise GrowwAuthError(
                "TOTP flow needs pyotp. Run `pip install pyotp`."
            ) from e
        totp = pyotp.TOTP(totp_secret).now()
        token = _exchange_for_access_token(GrowwAPI, api_key=api_key, totp=totp)
        return GrowwAPI(token)

    if api_key and api_secret:
        log.info("Groww auth: API key + secret flow. "
                 "Remember to click 'Approve' on the Groww Cloud console daily.")
        token = _exchange_for_access_token(GrowwAPI, api_key=api_key, secret=api_secret)
        return GrowwAPI(token)

    raise GrowwAuthError(
        "No usable Groww credentials found in environment.\n"
        "Set ONE of:\n"
        "  • GROWW_ACCESS_TOKEN (direct token)\n"
        "  • GROWW_API_KEY + GROWW_TOTP_SECRET (TOTP flow — recommended)\n"
        "  • GROWW_API_KEY + GROWW_API_SECRET (requires daily approval)"
    )


def _exchange_for_access_token(GrowwAPI, **kwargs) -> str:
    """Call GrowwAPI.get_access_token(...) with the right kwargs. Defensive about
    the SDK changing its return shape across versions."""
    try:
        result = GrowwAPI.get_access_token(**kwargs)
    except Exception as e:
        hint = (
            "Daily approval may be missing — open the Groww Cloud Console and click "
            "'Approve' next to your API key. If you don't want to do this daily, "
            "switch to the TOTP flow."
            if "secret" in kwargs else
            "Check that GROWW_API_KEY (TOTP token) and GROWW_TOTP_SECRET are correct."
        )
        raise GrowwAuthError(f"get_access_token failed: {e!r}. {hint}") from e

    # The SDK has historically returned either the raw token string or a dict.
    if isinstance(result, str):
        return result
    if isinstance(result, dict):
        for key in ("access_token", "accessToken", "token"):
            if key in result and isinstance(result[key], str):
                return result[key]
    if hasattr(result, "access_token"):
        return str(result.access_token)
    raise GrowwAuthError(f"Unexpected get_access_token() return shape: {type(result).__name__}")

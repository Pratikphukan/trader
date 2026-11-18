"""LiveFeed — sources live/replayed prices and forwards them to subscribers.

The strategy doesn't talk to this directly; the engine subscribes here and
forwards price updates into the broker (for fill simulation) and the
strategy (for signal generation).

Three data sources:
  - poll_live(): polls Groww's REST batch-LTP endpoint on an interval. This is
    the DEFAULT for paper/live because the REST endpoint is verified working and
    far more robust than the WebSocket wiring. Well within rate limits: one
    batch call per interval covers the whole watchlist.
  - start_live(): subscribes to the Groww WebSocket feed. Lower latency but the
    SDK's token-discovery is version-sensitive; treat as experimental.
  - replay_from_dataframes(): drives off historical candles (backtests / offline).
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Iterable, Optional

import pandas as pd

log = logging.getLogger(__name__)

PriceCallback = Callable[[str, float], None]


class LiveFeed:
    def __init__(self, symbols: Iterable[str], client=None) -> None:
        self.symbols = list(symbols)
        self._callbacks: list[PriceCallback] = []
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._client = client  # may be None until start_live() is called

    def on_price(self, cb: PriceCallback) -> None:
        self._callbacks.append(cb)

    def _emit(self, symbol: str, price: float) -> None:
        for cb in self._callbacks:
            try:
                cb(symbol, price)
            except Exception:
                log.exception("price callback raised")

    # ----------------- real Groww WebSocket -----------------
    def start_live(self) -> None:
        """Subscribe to Groww live feed in a background thread."""
        try:
            from growwapi import GrowwFeed  # type: ignore
        except ImportError as e:
            raise ImportError("growwapi not installed; cannot start live feed.") from e

        if self._client is None:
            from trader.groww_auth import get_groww_client
            self._client = get_groww_client()

        api = self._client
        feed = GrowwFeed(api)

        # The feed expects exchange_token, which is looked up via instruments.csv
        # in the Groww SDK. The exact discovery API depends on the SDK version;
        # we use a best-effort lookup and skip unknown symbols.
        instruments = []
        for sym in self.symbols:
            token = self._resolve_exchange_token(api, sym)
            if token is None:
                log.warning("Could not resolve exchange_token for %s; skipping live feed for it.", sym)
                continue
            instruments.append({"exchange": "NSE", "segment": "CASH", "exchange_token": token})

        def _on_data(_meta):
            try:
                ltp_map = feed.get_ltp()
            except Exception:
                log.exception("feed.get_ltp() failed")
                return
            for sym in self.symbols:
                price = self._lookup_ltp(ltp_map, sym)
                if price is not None:
                    self._emit(sym, price)

        feed.subscribe_ltp(instruments, on_data_received=_on_data)

        def _run():
            try:
                feed.consume()  # blocking
            except Exception:
                log.exception("live feed consume() crashed")

        self._thread = threading.Thread(target=_run, name="groww-live-feed", daemon=True)
        self._thread.start()
        log.info("Live feed started for %d symbols.", len(instruments))

    def stop(self) -> None:
        self._stop_event.set()

    # ----------------- REST polling (default for paper/live) -----------------
    def poll_live(
        self,
        interval_s: float = 3.0,
        segment: Optional[str] = None,
        run_in_thread: bool = True,
        is_open: Optional[Callable[[], bool]] = None,
        seconds_until_open: Optional[Callable[[], float]] = None,
    ) -> None:
        """Poll Groww's batch-LTP REST endpoint every `interval_s` seconds.

        Uses get_ltp(exchange_trading_symbols=("NSE_RELIANCE", ...), segment=...)
        which returns {"NSE_RELIANCE": 1338.4, ...}. One call covers all symbols,
        so the rate-limit cost is 1 request per interval regardless of watchlist
        size — trivially under the 10 req/sec Live-Data limit.

        Market-aware idling: if `is_open` is supplied and returns False, the loop
        makes NO API calls — it sleeps (waking at most every few minutes to honor
        a stop request and re-check) until the market reopens. This avoids tens of
        thousands of pointless overnight/weekend requests on a multi-day run.
        """
        from growwapi import GrowwAPI  # type: ignore

        if self._client is None:
            from trader.groww_auth import get_groww_client
            self._client = get_groww_client()
        client = self._client
        seg = segment or GrowwAPI.SEGMENT_CASH

        # Cap idle naps so we stay responsive to stop + reopen even if the
        # "seconds until open" estimate is off (e.g. holiday-list drift).
        max_idle_nap_s = 300.0

        # Groww batch-LTP keys are "<EXCHANGE>_<SYMBOL>"; map back to bare symbol.
        exch_symbols = tuple(f"NSE_{s}" for s in self.symbols)
        key_to_symbol = {f"NSE_{s}": s for s in self.symbols}

        def _poll_once() -> None:
            try:
                ltp_map = client.get_ltp(
                    exchange_trading_symbols=exch_symbols, segment=seg, timeout=5,
                )
            except Exception:
                log.exception("get_ltp poll failed")
                return
            if not isinstance(ltp_map, dict):
                return
            for key, price in ltp_map.items():
                sym = key_to_symbol.get(key, key)
                try:
                    self._emit(sym, float(price))
                except (TypeError, ValueError):
                    continue

        def _loop() -> None:
            log.info("Polling live LTP every %.1fs for %d symbols.",
                     interval_s, len(self.symbols))
            was_idle = False
            while not self._stop_event.is_set():
                if is_open is None or is_open():
                    if was_idle:
                        log.info("Market reopened — resuming live polling.")
                        was_idle = False
                    _poll_once()
                    self._stop_event.wait(interval_s)
                else:
                    if not was_idle:
                        secs = seconds_until_open() if seconds_until_open else max_idle_nap_s
                        hrs = secs / 3600 if secs and secs > 0 else 0
                        log.info("Market closed — pausing API polls, idling "
                                 "(~%.1fh to next open). No requests until then.", hrs)
                        was_idle = True
                    secs = seconds_until_open() if seconds_until_open else max_idle_nap_s
                    nap = max(5.0, min(secs if secs and secs > 0 else max_idle_nap_s, max_idle_nap_s))
                    self._stop_event.wait(nap)

        if run_in_thread:
            self._thread = threading.Thread(target=_loop, name="groww-ltp-poll", daemon=True)
            self._thread.start()
        else:
            _loop()

    # ----------------- backtest / paper replay -----------------
    def replay_from_dataframes(
        self,
        candles_by_symbol: dict[str, pd.DataFrame],
        speed_x: float = 0.0,
    ) -> None:
        """Drive the feed off historical close prices.

        speed_x=0 replays as fast as possible (for backtests);
        speed_x=1 sleeps between candles to simulate real time.
        """
        # Union of timestamps so symbols stay aligned per bar.
        all_index = sorted({ts for df in candles_by_symbol.values() for ts in df.index})
        for ts in all_index:
            for sym, df in candles_by_symbol.items():
                if ts in df.index:
                    self._emit(sym, float(df.loc[ts, "close"]))
            if speed_x > 0:
                time.sleep(speed_x)

    # ----------------- helpers -----------------
    @staticmethod
    def _resolve_exchange_token(api, symbol: str) -> Optional[str]:
        """Look up exchange_token from the SDK's instrument map. Best-effort."""
        for method in ("get_instrument_by_symbol", "get_exchange_token", "get_instrument"):
            fn = getattr(api, method, None)
            if fn is None:
                continue
            try:
                result = fn(trading_symbol=symbol, exchange="NSE", segment="CASH")
                if isinstance(result, dict):
                    for k in ("exchange_token", "token"):
                        if k in result:
                            return str(result[k])
                elif hasattr(result, "exchange_token"):
                    return str(result.exchange_token)
            except Exception:
                continue
        return None

    @staticmethod
    def _lookup_ltp(ltp_map, symbol: str) -> Optional[float]:
        if isinstance(ltp_map, dict):
            val = ltp_map.get(symbol)
            if isinstance(val, dict):
                return float(val.get("ltp") or val.get("last_price") or 0) or None
            if isinstance(val, (int, float)):
                return float(val)
        return None

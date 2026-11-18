"""Main event loop for paper / live trading.

Flow per tick:
  1. New price arrives from LiveFeed.
  2. Update broker's mark-to-market (PaperBroker only).
  3. Re-fetch latest candles for the symbol (cached).
  4. Strategy produces a Signal.
  5. RiskManager.evaluate() decides if the order is allowed and what size.
  6. Order placed via broker.
  7. Everything logged to logs/<mode>_<date>.jsonl.
"""
from __future__ import annotations

import argparse
import json
import logging
import signal
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Event
from typing import Optional

import pandas as pd

from config.settings import SETTINGS
from trader import persistence
from trader.broker import get_broker
from trader.broker.base import Order, OrderSide, OrderType, Position
from trader.broker.paper_broker import PaperBroker
from trader.data.historical import GrowwHistoricalProvider
from trader.data.live_feed import LiveFeed
from trader.market_hours import (
    is_market_open,
    seconds_until_open,
    session_ended_for_day,
    session_status,
)
from trader.regime import MarketRegime, RegimeDetector
from trader.risk import RiskManager
from trader.strategies import get_strategy

log = logging.getLogger("trader.engine")


class Engine:
    def __init__(
        self,
        strategy_name: str,
        confirm_live: bool = False,
        data_source: str = "auto",
        poll_interval_s: float = 3.0,
        ignore_market_hours: bool = False,
        reset_state: bool = False,
        until_close: bool = False,
        disable_regime: bool = False,
    ) -> None:
        self.settings = SETTINGS
        if self.settings.is_live() and not confirm_live:
            raise RuntimeError(
                "TRADING_MODE=live but --confirm-live not passed. "
                "Refusing to place real orders. This is a deliberate safety gate."
            )

        self.strategy_name = strategy_name
        self.strategy = get_strategy(strategy_name)
        # Paper broker is seeded from settings.starting_cash; live broker takes
        # no seed (the real Groww balance is the source of truth).
        if self.settings.trading_mode.lower() == "paper":
            self.broker = get_broker(self.settings.trading_mode,
                                     starting_cash=self.settings.starting_cash)
        else:
            self.broker = get_broker(self.settings.trading_mode)
        self.risk = RiskManager(limits=self.settings.risk)

        # Baseline for TRUE (total) P&L = current equity - starting capital.
        # Paper mode seeds the broker with a fixed cash amount, captured here
        # before any state restore, so total P&L stays correct across restarts.
        # Live mode has no fixed seed (Groww is the source of truth), so we skip
        # total P&L there and show realized P&L only.
        self._starting_equity = (
            self.broker.equity() if isinstance(self.broker, PaperBroker) else None
        )

        self.data_source = data_source
        self.poll_interval_s = poll_interval_s
        self.ignore_market_hours = ignore_market_hours
        self.reset_state = reset_state
        self.until_close = until_close
        self._gate_market_hours = False  # set in run() once data source is known

        # Persistence only applies to paper mode (live uses Groww as truth).
        self._persist = isinstance(self.broker, PaperBroker)
        self._state_path = persistence.state_path(
            self.settings.logs_dir, self.settings.trading_mode, strategy_name,
        )
        self._lock = persistence.StateLock(self._state_path) if self._persist else None

        self._candle_cache: dict[str, pd.DataFrame] = {}
        self._index_cache: pd.DataFrame | None = None
        self._stop = Event()
        self._log_path = self._init_log_file()

        # NEVER fall back to synthetic data in the trading engine. A silent
        # fallback once caused the engine to "paper trade" on random-walk prices
        # (~Rs.1000 for every symbol), book fake P&L, and persist garbage state.
        # Synthetic data is only legitimate for offline backtests
        # (`python -m trader.backtest --synthetic`). If real market data can't be
        # initialized, refuse to run.
        try:
            self._historical = GrowwHistoricalProvider()
        except Exception as e:
            raise RuntimeError(
                "Could not initialize Groww market data (auth/historical failed): "
                f"{e!r}. The trading engine refuses to run on synthetic/fake data. "
                "Fix your Groww credentials / daily approval and retry."
            ) from e

        # CLI --no-regime-filter overrides the settings default for this run.
        self._regime_enabled = self.settings.regime.enabled and not disable_regime
        self._detector = RegimeDetector(
            fast_window=self.settings.regime.fast_window,
            slow_window=self.settings.regime.slow_window,
            slope_lookback=self.settings.regime.slope_lookback,
        )

    def _init_log_file(self) -> Path:
        self.settings.logs_dir.mkdir(exist_ok=True, parents=True)
        path = self.settings.logs_dir / f"{self.settings.trading_mode}_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.jsonl"
        path.touch()
        return path

    def _log_event(self, event_type: str, **kv) -> None:
        record = {"ts": datetime.now(timezone.utc).isoformat(), "event": event_type, **kv}
        with self._log_path.open("a") as f:
            f.write(json.dumps(record, default=str) + "\n")

    def _save_state(self) -> None:
        if not self._persist:
            return
        try:
            persistence.save_state(
                self._state_path, self.broker, self.risk,
                strategy=self.strategy_name, mode=self.settings.trading_mode,
                starting_equity=self._starting_equity,
            )
        except Exception:
            log.exception("Failed to save state (continuing).")

    def _load_state(self) -> None:
        if not self._persist:
            return
        if self.reset_state:
            persistence.clear_state(self._state_path)
            log.info("State reset requested — starting fresh.")
            return
        data = persistence.load_state(self._state_path)
        if not data:
            log.info("No prior state found — starting fresh at ₹%.0f.",
                     self.broker.get_cash_balance())
            return
        try:
            self.broker.restore(data["broker"])
            self.risk.restore(data["risk"])
            # Keep the original seed baseline so total P&L stays correct across
            # restarts (don't reset it to the post-restore equity).
            if data.get("starting_equity") is not None:
                self._starting_equity = float(data["starting_equity"])
        except Exception:
            log.exception("State file unreadable/incompatible — starting fresh.")
            return
        positions = self.broker.get_positions()
        held = ", ".join(f"{p.symbol}:{p.quantity}" for p in positions) or "flat"
        log.info("Restored state from %s (saved %s)", self._state_path.name, data.get("saved_at"))
        log.info("  cash=₹%.0f  positions=[%s]  today's_pnl=₹%.0f  orders_today=%d",
                 self.broker.get_cash_balance(), held, self.risk.daily_pnl(),
                 self.risk.snapshot().get("orders_placed", 0))

    def warm_up(self) -> None:
        log.info("Warming up — pulling history for %d symbols.", len(self.settings.watchlist))
        for sym in self.settings.watchlist:
            df = self._historical.get_candles(sym, interval=self.settings.candle_interval, days=120)
            if df.empty:
                log.warning("No history for %s; skipping.", sym)
                continue
            self._candle_cache[sym] = df

        if self._regime_enabled:
            idx = self.settings.regime.index_symbol
            # Pull plenty of index history so the regime classifier is already
            # warm — same reason as in backtest.py.
            warmup_extra = (self.settings.regime.slow_window
                            + self.settings.regime.slope_lookback) * 2
            log.info("Fetching market index %s for regime classification.", idx)
            try:
                self._index_cache = self._historical.get_candles(
                    idx, interval=self.settings.candle_interval,
                    days=120 + warmup_extra,
                )
                if self._index_cache.empty:
                    raise RuntimeError("index returned no candles")
            except Exception as e:
                log.warning("Regime filter disabled — index fetch failed: %s", e)
                self._regime_enabled = False

    def on_price(self, symbol: str, price: float) -> None:
        # Mark-to-market always (so equity is current even outside hours).
        if isinstance(self.broker, PaperBroker):
            self.broker.update_price(symbol, price)

        # Don't generate signals or place orders outside market hours.
        if self._gate_market_hours and not is_market_open():
            return

        if symbol not in self._candle_cache:
            return
        df = self._candle_cache[symbol]
        # Append a synthetic "current bar" with this price as the close so the
        # strategy can react intra-bar. This bar is overwritten on the next tick.
        last_ts = df.index[-1]
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        if last_ts.date() == now.date():
            df.loc[last_ts, "close"] = price
        else:
            new_row = pd.DataFrame(
                {"open": [price], "high": [price], "low": [price], "close": [price], "volume": [0]},
                index=[pd.Timestamp(now)],
            )
            df = pd.concat([df, new_row])
            self._candle_cache[symbol] = df

        positions = self.broker.get_positions()
        current_qty = next((p.quantity for p in positions if p.symbol == symbol), 0)
        if hasattr(self.strategy, "update_universe"):
            self.strategy.update_universe(self._candle_cache)
        sig = self.strategy.generate_signal(symbol, df, current_qty)
        if sig.action.value == "HOLD":
            return

        current_regime = MarketRegime.UNKNOWN
        if self._regime_enabled and self._index_cache is not None:
            current_regime = self._detector.classify(self._index_cache)

        self._log_event("signal", symbol=symbol, action=sig.action.value,
                        reason=sig.reason, regime=current_regime.value)

        if (self._regime_enabled
                and sig.action.value == "BUY"
                and current_regime not in self.strategy.buy_allowed_regimes):
            self._log_event("regime_block", symbol=symbol, regime=current_regime.value,
                            allowed=[r.value for r in self.strategy.buy_allowed_regimes])
            log.info("Regime filter blocked BUY on %s (regime=%s, strategy allows %s)",
                     symbol, current_regime.value,
                     [r.value for r in self.strategy.buy_allowed_regimes])
            return

        side = OrderSide.BUY if sig.action.value == "BUY" else OrderSide.SELL
        decision = self.risk.evaluate(
            side=side,
            symbol=symbol,
            reference_price=sig.reference_price or price,
            positions=positions,
            cash=self.broker.get_cash_balance(),
        )
        if not decision.approved:
            self._log_event("risk_block", symbol=symbol, reason=decision.reason)
            log.info("Risk blocked %s on %s: %s", sig.action.value, symbol, decision.reason)
            return

        limit_price = self._limit_price(side, sig.reference_price or price)
        order = Order(
            symbol=symbol,
            side=side,
            quantity=decision.quantity,
            order_type=OrderType.LIMIT,
            price=limit_price,
        )
        placed = self.broker.place_order(order)
        self.risk.record_order_placed()
        if side == OrderSide.SELL and placed.average_fill_price is not None:
            avg_cost = next((p.average_price for p in positions if p.symbol == symbol), 0.0)
            self.risk.record_fill(side, placed.average_fill_price, placed.filled_quantity, avg_cost)

        self._log_event(
            "order",
            symbol=symbol, side=side.value, qty=decision.quantity, price=limit_price,
            status=placed.status.value, reject_reason=placed.reject_reason,
            order_id=placed.order_id,
        )
        log.info("ORDER %s %s %dx@%.2f → %s", side.value, symbol, decision.quantity,
                 limit_price, placed.status.value)
        # Persist immediately after any order so a crash can't lose it.
        self._save_state()

    def _limit_price(self, side: OrderSide, ref: float) -> float:
        offset = self.settings.strategy.limit_offset_pct
        if side == OrderSide.BUY:
            return round(ref * (1 + offset), 2)  # slightly above LTP to get filled
        return round(ref * (1 - offset), 2)

    def _resolve_data_source(self) -> str:
        """Decide between live polling and historical replay.

        auto → 'poll' if we have a Groww client available, else 'replay'.
        """
        if self.data_source != "auto":
            return self.data_source
        client = getattr(self._historical, "_client", None)
        if client is None:
            # Should be unreachable (we hard-fail in __init__ without a real
            # provider), but guard anyway: never silently degrade paper/live
            # trading into a synthetic replay.
            raise RuntimeError(
                "No live Groww client available; refusing to silently fall back "
                "to a synthetic replay. Check Groww credentials/approval, or run "
                "an explicit backtest instead."
            )
        return "poll"

    def run(self) -> None:
        if self._lock is not None:
            self._lock.acquire()
        try:
            self._run_inner()
        finally:
            if self._lock is not None:
                self._lock.release()

    def _run_inner(self) -> None:
        # In --until-close mode, if today's session is already over (after 15:30,
        # or a weekend/holiday), there's nothing to do — exit before the expensive
        # history warm-up so a daily scheduler cleanly no-ops on closed days.
        if (self.until_close and not self.ignore_market_hours
                and self.data_source != "replay" and session_ended_for_day()):
            log.info("--until-close set and no trading session remains today (%s). "
                     "Nothing to do; exiting.", session_status())
            return

        self.warm_up()
        self._load_state()
        feed = LiveFeed(symbols=list(self.settings.watchlist))
        feed.on_price(self.on_price)
        # Reuse the historical provider's authenticated client if present.
        feed._client = getattr(self._historical, "_client", None)

        signal.signal(signal.SIGINT, lambda *_: self._stop.set())
        signal.signal(signal.SIGTERM, lambda *_: self._stop.set())

        source = self._resolve_data_source()
        # Market-hours gating applies only to live data, not historical replay.
        self._gate_market_hours = (source != "replay") and not self.ignore_market_hours

        mode_banner = "LIVE TRADING" if self.settings.is_live() else "PAPER TRADING"
        if source == "replay":
            log.info("%s — historical replay (NOT live). This is effectively a backtest.",
                     mode_banner)
            feed.replay_from_dataframes(self._candle_cache, speed_x=0.0)
            self._summarize()
            return

        # Live data path (poll or websocket).
        if self.settings.is_live():
            log.warning("=== LIVE TRADING ACTIVE (REAL MONEY) ===  watchlist=%s",
                        self.settings.watchlist)
        else:
            log.info("=== PAPER TRADING vs LIVE MARKET ===  watchlist=%s",
                     self.settings.watchlist)
        log.info("Market session: %s", session_status())
        if self._gate_market_hours and not is_market_open():
            wait = seconds_until_open()
            log.warning("Market is CLOSED. Engine will idle and only act once it opens "
                        "(in ~%.1f hours). Ctrl-C to quit.", wait / 3600 if wait > 0 else 0)

        # Pass market-hours awareness to the feed so it makes zero API calls
        # while the market is closed (unless gating is disabled).
        market_open_fn = None if not self._gate_market_hours else is_market_open
        until_open_fn = None if not self._gate_market_hours else seconds_until_open

        if source == "websocket":
            feed.start_live()
        else:  # poll
            feed.poll_live(
                interval_s=self.poll_interval_s,
                is_open=market_open_fn,
                seconds_until_open=until_open_fn,
            )

        if self.until_close:
            log.info("Running until market close (15:30 IST), then exiting.")

        try:
            last_status = 0.0
            while not self._stop.is_set():
                self._stop.wait(1)
                now = time.monotonic()
                open_now = is_market_open()
                # Heartbeat often when open, sparsely when idle overnight.
                status_interval = 30 if open_now else 300
                if now - last_status >= status_interval:
                    self._log_status()
                    last_status = now
                # Auto-stop once today's session has ended (daily-scheduler mode).
                if self.until_close and self._gate_market_hours and session_ended_for_day():
                    log.info("Market closed for the day — --until-close triggered, stopping.")
                    self._stop.set()
        finally:
            feed.stop()
            self._summarize()

    def _log_status(self) -> None:
        positions = self.broker.get_positions()
        cash = self.broker.get_cash_balance()
        equity = cash + sum(p.market_value for p in positions)
        held = ", ".join(f"{p.symbol}:{p.quantity}@{p.average_price:.1f}" for p in positions) or "flat"
        log.info("[%s] equity=₹%.0f cash=₹%.0f %s (today realized ₹%+.0f) | %s",
                 "OPEN" if is_market_open() else "closed",
                 equity, cash, self._pnl_str(equity), self.risk.daily_pnl(), held)
        # Periodic checkpoint so mark-to-market + position state stays fresh on disk.
        self._save_state()

    def _pnl_str(self, equity: float) -> str:
        """Total P&L since the account was seeded (not just today's realized)."""
        if self._starting_equity is None:
            return "P&L=n/a"
        total = equity - self._starting_equity
        pct = (total / self._starting_equity * 100) if self._starting_equity else 0.0
        return f"P&L=₹{total:+.0f} ({pct:+.2f}%)"

    def _summarize(self) -> None:
        positions = self.broker.get_positions()
        cash = self.broker.get_cash_balance()
        equity = cash + sum(p.market_value for p in positions)
        total_pnl = (equity - self._starting_equity
                     if self._starting_equity is not None else None)
        total_str = f"₹{total_pnl:+.2f}" if total_pnl is not None else "n/a"
        log.info("=== SESSION END === cash=₹%.2f equity=₹%.2f total_pnl=%s "
                 "open_positions=%d (today realized ₹%.2f)",
                 cash, equity, total_str, len(positions), self.risk.daily_pnl())
        self._log_event("session_end", cash=cash, equity=equity,
                        starting_equity=self._starting_equity, total_pnl=total_pnl,
                        positions=[(p.symbol, p.quantity, p.average_price) for p in positions],
                        daily_pnl=self.risk.daily_pnl())
        # Final checkpoint so the next run resumes exactly here.
        self._save_state()
        if self._persist:
            log.info("State saved to %s — next run resumes from here (use --reset to start fresh).",
                     self._state_path.name)


def _setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )


def main(argv: Optional[list[str]] = None) -> int:
    from trader.strategies import list_strategies
    parser = argparse.ArgumentParser(description="trader — paper/live trading engine")
    parser.add_argument("--strategy", choices=list_strategies(), default="sma")
    parser.add_argument("--confirm-live", action="store_true",
                        help="Required to actually trade real money when TRADING_MODE=live.")
    parser.add_argument("--data-source", choices=["auto", "poll", "websocket", "replay"],
                        default="auto",
                        help="auto: live-poll if creds available else replay. "
                             "poll: REST batch-LTP polling (recommended). "
                             "websocket: experimental WS feed. replay: historical (backtest).")
    parser.add_argument("--poll-interval", type=float, default=3.0,
                        help="Seconds between LTP polls in 'poll' mode.")
    parser.add_argument("--ignore-market-hours", action="store_true",
                        help="Trade even when NSE is closed (for testing only).")
    parser.add_argument("--reset", action="store_true",
                        help="Discard saved paper state and start fresh from configured cash.")
    parser.add_argument("--until-close", action="store_true",
                        help="Auto-stop at market close (15:30 IST) instead of running "
                             "until Ctrl-C. Ideal for a daily-scheduled restart.")
    parser.add_argument("--no-regime-filter", action="store_true",
                        help="Disable the market-regime BUY gate for this run "
                             "(trade in all regimes).")
    args = parser.parse_args(argv)

    _setup_logging(SETTINGS.log_level)
    engine = Engine(
        strategy_name=args.strategy,
        confirm_live=args.confirm_live,
        data_source=args.data_source,
        poll_interval_s=args.poll_interval,
        ignore_market_hours=args.ignore_market_hours,
        reset_state=args.reset,
        until_close=args.until_close,
        disable_regime=args.no_regime_filter,
    )
    engine.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())

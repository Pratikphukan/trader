"""Short-side backtest — RESEARCH ONLY, never wired into live/paper trading.

Answers one question: "would shorting breakdowns have made money over the last
N days?" It deliberately bypasses the long-only RiskManager (which rejects
SELL-to-open) and instead does its own short position sizing, while reusing
PaperBroker for realistic fills, brokerage and STT. PaperBroker already handles
negative positions correctly for cash flow and mark-to-market equity:

  - SELL to open  -> cash increases by (proceeds - costs), position goes negative.
  - Price falls   -> negative position's market_value falls -> equity rises (profit).
  - BUY to cover  -> cash decreases by (cost + brokerage), position returns to 0.

Caveats (read before trusting the number):
  - Real Indian retail shorting on equities is INTRADAY ONLY (MIS) — you cannot
    hold an equity short overnight. This backtest holds shorts across days, so it
    OVERSTATES what you could actually capture on cash equities. Treat the result
    as "is there a tradable edge at all?", not "this is my P&L".
  - No borrow fees / margin interest modeled.
  - Same survivorship caveat as the long backtest.
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime
from typing import Optional

import pandas as pd

from config.settings import SETTINGS
from trader.backtest import _safe_provider, _summarize
from trader.broker.base import Order, OrderSide, OrderType
from trader.broker.paper_broker import PaperBroker
from trader.data.historical import SyntheticHistoricalProvider
from trader.regime import MarketRegime, RegimeDetector
from trader.strategies.donchian_short import DonchianShort

log = logging.getLogger("trader.backtest_short")


def run_short_backtest(
    symbols: list[str],
    days: int = 90,
    starting_cash: float = 25_000.0,
    use_synthetic: bool = False,
    strategy: Optional[DonchianShort] = None,
    history: dict[str, pd.DataFrame] | None = None,
    index_history: pd.DataFrame | None = None,
    use_regime_filter: bool | None = None,
    write_csv: bool = True,
) -> dict:
    """Replay history through a SHORT strategy and report performance.

    SELL signals open shorts (gated by the strategy's `short_allowed_regimes`);
    BUY signals cover them. Cover signals are never regime-gated — closing risk
    is always allowed.
    """
    strategy = strategy or DonchianShort()
    broker = PaperBroker(starting_cash=starting_cash)

    if use_regime_filter is None:
        use_regime_filter = SETTINGS.regime.enabled
    short_regimes = getattr(strategy, "short_allowed_regimes", (MarketRegime.BEAR,))

    detector = RegimeDetector(
        fast_window=SETTINGS.regime.fast_window,
        slow_window=SETTINGS.regime.slow_window,
        slope_lookback=SETTINGS.regime.slope_lookback,
    )

    if history is None:
        provider = SyntheticHistoricalProvider() if use_synthetic else _safe_provider()
        history = {s: provider.get_candles(s, interval=SETTINGS.candle_interval, days=days) for s in symbols}
    history = {s: df for s, df in history.items() if not df.empty}
    if not history:
        raise RuntimeError("No historical data — try --synthetic or check API credentials.")

    # Warm the regime detector with extra bars before the window (same trick as
    # the long backtest) so day 1 already has a regime classification.
    if use_regime_filter and index_history is None:
        provider = SyntheticHistoricalProvider() if use_synthetic else _safe_provider()
        warmup_extra_days = int((SETTINGS.regime.slow_window + SETTINGS.regime.slope_lookback) * 1.6)
        try:
            index_history = provider.get_candles(
                SETTINGS.regime.index_symbol, interval=SETTINGS.candle_interval,
                days=days + warmup_extra_days,
            )
        except Exception as e:
            log.warning("Failed to fetch index %s for regime filter: %s. Disabling filter.",
                        SETTINGS.regime.index_symbol, e)
            use_regime_filter = False
        if index_history is not None and index_history.empty:
            use_regime_filter = False

    # Short sizing: cap each short's notional at the per-position limit and cap
    # the number of concurrent shorts. We size off the fixed limit (not cash),
    # because shorting ADDS cash and basing size on a growing balance would let
    # exposure balloon unrealistically.
    max_notional = SETTINGS.risk.max_capital_per_position_inr
    max_concurrent = SETTINGS.risk.max_concurrent_positions

    regime_counts: dict[MarketRegime, int] = {r: 0 for r in MarketRegime}
    blocked_short_signals = 0
    trades: list[dict] = []
    equity_curve: list[tuple[datetime, float]] = []

    all_dates = sorted({ts for df in history.values() for ts in df.index})
    for ts in all_dates:
        for sym, df in history.items():
            if ts in df.index:
                broker.update_price(sym, float(df.loc[ts, "close"]))

        current_regime = MarketRegime.UNKNOWN
        if use_regime_filter and index_history is not None:
            current_regime = detector.classify(index_history.loc[:ts])
        regime_counts[current_regime] += 1

        for sym, df in history.items():
            slice_ = df.loc[:ts]
            if slice_.empty:
                continue
            positions = broker.get_positions()
            qty_held = next((p.quantity for p in positions if p.symbol == sym), 0)
            sig = strategy.generate_signal(sym, slice_, qty_held)
            if sig.action.value == "HOLD":
                continue

            price = float(slice_["close"].iloc[-1])

            if sig.action.value == "SELL":  # open a short
                if qty_held != 0:
                    continue
                if use_regime_filter and current_regime not in short_regimes:
                    blocked_short_signals += 1
                    continue
                open_shorts = [p for p in positions if p.quantity < 0]
                if len(open_shorts) >= max_concurrent:
                    continue
                qty = int(max_notional // price)
                if qty <= 0:
                    continue
                order = broker.place_order(Order(
                    symbol=sym, side=OrderSide.SELL, quantity=qty,
                    order_type=OrderType.LIMIT, price=price,
                ))
                if order.status.value == "FILLED":
                    trades.append({
                        "ts": ts, "symbol": sym, "side": "SELL", "qty": order.filled_quantity,
                        "price": order.average_fill_price, "reason": sig.reason,
                    })

            elif sig.action.value == "BUY":  # cover an existing short
                if qty_held >= 0:
                    continue
                cover_qty = abs(qty_held)
                order = broker.place_order(Order(
                    symbol=sym, side=OrderSide.BUY, quantity=cover_qty,
                    order_type=OrderType.LIMIT, price=price,
                ))
                if order.status.value == "FILLED":
                    trades.append({
                        "ts": ts, "symbol": sym, "side": "BUY", "qty": order.filled_quantity,
                        "price": order.average_fill_price, "reason": sig.reason,
                    })

        equity_curve.append((ts, broker.equity()))

    # Force-cover any shorts still open at the end so the final equity reflects a
    # realized, flat book (otherwise it carries open mark-to-market).
    for p in broker.get_positions():
        if p.quantity < 0:
            broker.place_order(Order(
                symbol=p.symbol, side=OrderSide.BUY, quantity=abs(p.quantity),
                order_type=OrderType.LIMIT, price=p.last_price,
            ))
            trades.append({
                "ts": all_dates[-1] if all_dates else None, "symbol": p.symbol,
                "side": "BUY", "qty": abs(p.quantity), "price": p.last_price,
                "reason": "force-cover at end of backtest",
            })
    if equity_curve and all_dates:
        equity_curve[-1] = (all_dates[-1], broker.equity())

    summary = _summarize("donchian_short", broker, trades, equity_curve, starting_cash, write_csv=write_csv)
    # _summarize pairs BUY->SELL (long). For shorts the round trip is SELL->BUY,
    # so recompute the win rate with short semantics (profit when sold high,
    # covered lower).
    summary.update(_short_win_rate(trades))
    summary["regime_filter"] = use_regime_filter
    summary["regime_blocked_shorts"] = blocked_short_signals
    total_bars = sum(regime_counts.values())
    if total_bars:
        for r in MarketRegime:
            summary[f"pct_{r.value.lower()}"] = round(regime_counts[r] / total_bars * 100, 1)
    return summary


def _short_win_rate(trades: list[dict]) -> dict:
    """Pair each short entry (SELL) with its next cover (BUY) per symbol."""
    wins = losses = 0
    open_shorts: dict[str, list[dict]] = {}
    for t in trades:
        if t["side"] == "SELL":
            open_shorts.setdefault(t["symbol"], []).append(t)
        else:  # BUY = cover
            stack = open_shorts.get(t["symbol"], [])
            if stack:
                entry = stack.pop(0)
                # Short profits when cover price < entry price.
                if (t["price"] or 0) < (entry["price"] or 0):
                    wins += 1
                else:
                    losses += 1
    closed = wins + losses
    return {
        "closed_round_trips": closed,
        "win_rate_pct": round(wins / closed * 100, 1) if closed else 0.0,
    }


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Backtest-only SHORT strategy (research; not for live trading).")
    parser.add_argument("--symbols", default=",".join(SETTINGS.watchlist),
                        help="Comma-separated symbols.")
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--cash", type=float, default=25_000.0)
    parser.add_argument("--entry-window", type=int, default=20)
    parser.add_argument("--exit-window", type=int, default=10)
    parser.add_argument("--synthetic", action="store_true",
                        help="Use synthetic random-walk data (no API key needed).")
    parser.add_argument("--no-regime-filter", action="store_true",
                        help="Disable the BEAR-only regime gate (let all shorts through).")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    strategy = DonchianShort(entry_window=args.entry_window, exit_window=args.exit_window)
    result = run_short_backtest(
        symbols, days=args.days, starting_cash=args.cash, use_synthetic=args.synthetic,
        strategy=strategy, use_regime_filter=(False if args.no_regime_filter else None),
    )

    print("\n=== SHORT backtest summary (research only — intraday shorting not modeled) ===")
    for k, v in result.items():
        print(f"  {k:25s} {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

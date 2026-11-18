"""Backtest runner — replay history through the same strategy + risk code.

This intentionally reuses the PaperBroker and RiskManager so a backtest is
literally "what would have happened in paper mode if I'd run this for the
last N days?". No separate accounting code to drift out of sync.

Caveats baked in:
  - Fills at next bar's open (no peeking).
  - Brokerage + STT are charged via PaperBroker.
  - Slippage modeled as the limit-offset configured in settings.
  - Survivorship bias is NOT corrected — your watchlist today may not match
    your watchlist 3 months ago. For small backtests this is fine.
"""
from __future__ import annotations

import argparse
import dataclasses
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import pandas as pd

from config.settings import SETTINGS
from trader.broker.base import Order, OrderSide, OrderType
from trader.broker.paper_broker import PaperBroker
from trader.data.historical import GrowwHistoricalProvider, SyntheticHistoricalProvider
from trader.regime import MarketRegime, RegimeDetector
from trader.risk import RiskManager
from trader.strategies import get_strategy

log = logging.getLogger("trader.backtest")


def run_backtest(
    strategy_name: str,
    symbols: list[str],
    days: int = 90,
    starting_cash: float = 25_000.0,
    use_synthetic: bool = False,
    strategy=None,
    history: dict[str, pd.DataFrame] | None = None,
    write_csv: bool = True,
    index_history: pd.DataFrame | None = None,
    use_regime_filter: bool | None = None,
    max_position_inr: float | None = None,
    max_concurrent: int | None = None,
    max_daily_loss_inr: float | None = None,
    max_daily_orders: int | None = None,
) -> dict:
    """Run a backtest.

    Caller can pre-supply a configured `strategy` instance (skipping the registry
    lookup, useful for parameter sweeps) and pre-fetched `history`/`index_history`
    DataFrames (avoiding repeat API calls when sweeping many configs).

    Set `use_regime_filter=False` to bypass the filter for A/B comparison.

    The `max_*` overrides let you tune position sizing / risk limits per run
    (e.g. to test whether bigger positions amortize the flat per-order fee)
    without editing config/settings.py.
    """
    if strategy is None:
        strategy = get_strategy(strategy_name)
    broker = PaperBroker(starting_cash=starting_cash)

    limits = SETTINGS.risk
    overrides = {}
    if max_position_inr is not None:
        overrides["max_capital_per_position_inr"] = max_position_inr
    if max_concurrent is not None:
        overrides["max_concurrent_positions"] = max_concurrent
    if max_daily_loss_inr is not None:
        overrides["max_daily_loss_inr"] = max_daily_loss_inr
    if max_daily_orders is not None:
        overrides["max_daily_orders"] = max_daily_orders
    if overrides:
        limits = dataclasses.replace(limits, **overrides)
    risk = RiskManager(limits=limits)

    if use_regime_filter is None:
        use_regime_filter = SETTINGS.regime.enabled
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

    # Fetch market index history (Nifty 50 ETF) for regime classification.
    # CRITICAL: we fetch EXTRA bars before the test window so the detector is
    # already warm on day 1. Without this, the first ~60 days of a 180-day
    # backtest would be UNKNOWN (no classification), effectively disabling the
    # filter for the first third of the run.
    if use_regime_filter and index_history is None:
        provider = SyntheticHistoricalProvider() if use_synthetic else _safe_provider()
        warmup_extra_days = int(
            (SETTINGS.regime.slow_window + SETTINGS.regime.slope_lookback) * 1.6
        )
        try:
            index_history = provider.get_candles(
                SETTINGS.regime.index_symbol,
                interval=SETTINGS.candle_interval,
                days=days + warmup_extra_days,
            )
        except Exception as e:
            log.warning("Failed to fetch index %s for regime filter: %s. "
                        "Disabling filter for this run.", SETTINGS.regime.index_symbol, e)
            use_regime_filter = False
        if index_history is not None and index_history.empty:
            log.warning("Index %s returned no data; regime filter disabled.",
                        SETTINGS.regime.index_symbol)
            use_regime_filter = False

    regime_counts: dict[MarketRegime, int] = {r: 0 for r in MarketRegime}
    blocked_buy_signals = 0

    all_dates = sorted({ts for df in history.values() for ts in df.index})
    trades: list[dict] = []
    equity_curve: list[tuple[datetime, float]] = []

    for ts in all_dates:
        # Advance the risk manager's "today" to this bar so daily order/loss
        # limits reset per simulated day (not once for the whole backtest).
        bar_date = ts.date() if hasattr(ts, "date") else ts
        risk.clock = lambda d=bar_date: d

        for sym, df in history.items():
            if ts not in df.index:
                continue
            # Update mark-to-market.
            broker.update_price(sym, float(df.loc[ts, "close"]))

        # Classify the market regime AS OF this bar using only past data.
        current_regime = MarketRegime.UNKNOWN
        if use_regime_filter and index_history is not None:
            idx_slice = index_history.loc[:ts]
            current_regime = detector.classify(idx_slice)
        regime_counts[current_regime] += 1

        # Cross-sectional strategies (e.g. momentum) need the full universe view
        # before they can produce per-symbol signals. Call the optional hook.
        if hasattr(strategy, "update_universe"):
            slices = {s: d.loc[:ts] for s, d in history.items()}
            strategy.update_universe(slices)

        # Now generate signals on the slice up to (and including) this bar.
        for sym, df in history.items():
            slice_ = df.loc[:ts]
            if slice_.empty:
                continue
            positions = broker.get_positions()
            qty_held = next((p.quantity for p in positions if p.symbol == sym), 0)
            sig = strategy.generate_signal(sym, slice_, qty_held)
            if sig.action.value == "HOLD":
                continue

            # Regime filter: BUY signals are gated by the strategy's declared
            # allowed regimes. SELL signals always pass (closing is always OK).
            if (use_regime_filter
                    and sig.action.value == "BUY"
                    and current_regime not in strategy.buy_allowed_regimes):
                blocked_buy_signals += 1
                continue

            side = OrderSide.BUY if sig.action.value == "BUY" else OrderSide.SELL
            price = float(slice_["close"].iloc[-1])
            decision = risk.evaluate(
                side=side, symbol=sym, reference_price=price,
                positions=positions, cash=broker.get_cash_balance(),
            )
            if not decision.approved:
                continue
            order = broker.place_order(Order(
                symbol=sym, side=side, quantity=decision.quantity,
                order_type=OrderType.LIMIT, price=price,
            ))
            risk.record_order_placed()
            if order.status.value == "FILLED":
                if side == OrderSide.SELL:
                    avg_cost = next((p.average_price for p in positions if p.symbol == sym), 0.0)
                    risk.record_fill(side, order.average_fill_price or price,
                                     order.filled_quantity, avg_cost)
                trades.append({
                    "ts": ts, "symbol": sym, "side": side.value,
                    "qty": order.filled_quantity, "price": order.average_fill_price,
                    "reason": sig.reason,
                })

        equity_curve.append((ts, broker.equity()))

    label = strategy_name or getattr(strategy, "name", "custom")
    summary = _summarize(label, broker, trades, equity_curve, starting_cash, write_csv=write_csv)
    summary["regime_filter"] = use_regime_filter
    summary["regime_blocked_buys"] = blocked_buy_signals
    total_bars = sum(regime_counts.values())
    if total_bars:
        for r in MarketRegime:
            summary[f"pct_{r.value.lower()}"] = round(regime_counts[r] / total_bars * 100, 1)
    return summary


def _safe_provider():
    try:
        return GrowwHistoricalProvider()
    except Exception as e:
        log.warning("Groww historical unavailable (%s); using synthetic data.", e)
        return SyntheticHistoricalProvider()


def _summarize(strategy_name: str, broker: PaperBroker, trades: list[dict],
               equity_curve: list[tuple[datetime, float]], starting_cash: float,
               write_csv: bool = True) -> dict:
    final_equity = broker.equity()
    pnl = final_equity - starting_cash
    pct = pnl / starting_cash * 100

    eq_df = pd.DataFrame(equity_curve, columns=["ts", "equity"]).set_index("ts")
    daily_returns = eq_df["equity"].pct_change().dropna()
    sharpe = float(daily_returns.mean() / daily_returns.std() * (252 ** 0.5)) if len(daily_returns) > 1 and daily_returns.std() > 0 else 0.0

    running_max = eq_df["equity"].cummax()
    drawdown = (eq_df["equity"] - running_max) / running_max
    max_dd_pct = float(drawdown.min() * 100) if not drawdown.empty else 0.0

    # Pair buys with the next sell on the same symbol for win-rate.
    wins = losses = 0
    open_buys: dict[str, list[dict]] = {}
    for t in trades:
        if t["side"] == "BUY":
            open_buys.setdefault(t["symbol"], []).append(t)
        else:
            stack = open_buys.get(t["symbol"], [])
            if stack:
                entry = stack.pop(0)
                if (t["price"] or 0) > entry["price"]:
                    wins += 1
                else:
                    losses += 1
    closed = wins + losses
    win_rate = (wins / closed * 100) if closed else 0.0

    # Cost drag: net P&L already has charges baked in (PaperBroker deducts them
    # at fill). Gross P&L = what you'd have made with zero fees. The gap is the
    # drag the strategy has to overcome.
    charges = broker.total_charges()
    gross_pnl = pnl + charges
    cost_per_trip = (charges / closed) if closed else 0.0

    summary = {
        "strategy": strategy_name,
        "starting_cash": starting_cash,
        "final_equity": round(final_equity, 2),
        "gross_pnl_inr": round(gross_pnl, 2),
        "total_charges_inr": round(charges, 2),
        "pnl_inr": round(pnl, 2),
        "pnl_pct": round(pct, 2),
        "charges_pct_of_capital": round(charges / starting_cash * 100, 2),
        "cost_per_round_trip_inr": round(cost_per_trip, 2),
        "trades": len(trades),
        "closed_round_trips": closed,
        "win_rate_pct": round(win_rate, 1),
        "sharpe_annualized": round(sharpe, 2),
        "max_drawdown_pct": round(max_dd_pct, 2),
    }

    if write_csv:
        out_dir = SETTINGS.logs_dir
        out_dir.mkdir(exist_ok=True, parents=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        trades_path = out_dir / f"backtest_{strategy_name}_{stamp}.csv"
        pd.DataFrame(trades).to_csv(trades_path, index=False)
        eq_path = out_dir / f"backtest_{strategy_name}_{stamp}_equity.csv"
        eq_df.to_csv(eq_path)
        summary["trades_csv"] = str(trades_path)
        summary["equity_csv"] = str(eq_path)
    return summary


def main(argv: Optional[list[str]] = None) -> int:
    from trader.strategies import list_strategies
    parser = argparse.ArgumentParser(description="Backtest a strategy on historical data.")
    parser.add_argument("--strategy", choices=list_strategies(), required=True)
    parser.add_argument("--symbols", default=",".join(SETTINGS.watchlist),
                        help="Comma-separated symbols.")
    parser.add_argument("--days", type=int, default=90)
    parser.add_argument("--cash", type=float, default=SETTINGS.starting_cash)
    parser.add_argument("--synthetic", action="store_true",
                        help="Use synthetic random-walk data (no API key needed).")
    parser.add_argument("--no-regime-filter", action="store_true",
                        help="Disable the market-regime BUY gate (trade in all regimes).")
    parser.add_argument("--max-position", type=float, default=None,
                        help="Override max capital per position (₹). Bigger = less fee drag %%.")
    parser.add_argument("--max-concurrent", type=int, default=None,
                        help="Override max concurrent positions.")
    parser.add_argument("--max-daily-loss", type=float, default=None,
                        help="Override daily-loss kill-switch (₹).")
    parser.add_argument("--max-daily-orders", type=int, default=None,
                        help="Override max orders per (simulated) day.")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    result = run_backtest(
        args.strategy, symbols, args.days, args.cash, args.synthetic,
        use_regime_filter=(False if args.no_regime_filter else None),
        max_position_inr=args.max_position,
        max_concurrent=args.max_concurrent,
        max_daily_loss_inr=args.max_daily_loss,
        max_daily_orders=args.max_daily_orders,
    )

    print("\n=== Backtest summary ===")
    for k, v in result.items():
        print(f"  {k:25s} {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

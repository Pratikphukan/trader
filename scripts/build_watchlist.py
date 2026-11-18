"""Data-driven watchlist builder for Indian equities.

Answers "which stocks should I actually trade?" with a repeatable rule instead
of stock tips. The recipe (funds do a version of this):

  1. Start from a liquid index universe (NIFTY 50 / 100 / 500), pulled live from
     NSE's official constituent CSVs.
  2. LIQUIDITY FILTER — keep only names whose average daily traded value clears a
     turnover floor. Illiquid names give bad fills and the flat ₹20 fee eats a
     huge % of each small trade (we saw this wreck the short backtest).
  3. MOMENTUM RANK — of the survivors, take the top N by trailing return.

Output: a ranked table, a CSV in logs/, and a paste-ready Python tuple you can
drop straight into config/settings.py `watchlist`.

This is a RESEARCH/selection tool — it does not place orders. Review the list
before trading it. Past momentum does not guarantee future returns.

Usage:
    python -m scripts.build_watchlist --universe nifty100 --top 10
    python -m scripts.build_watchlist --universe nifty50 --min-turnover-cr 100
    python -m scripts.build_watchlist --synthetic   # offline smoke test
"""
from __future__ import annotations

import argparse
import io
import logging
import sys
from typing import Optional

import config.settings  # noqa: F401 — loads .env
import pandas as pd
import requests
from config.settings import SETTINGS
from trader.data.historical import GrowwHistoricalProvider, SyntheticHistoricalProvider

log = logging.getLogger("build_watchlist")

# NSE publishes index constituents as stable CSVs on its archive host. These are
# far more reliable to fetch than the bot-blocked JSON quote API.
_NSE_CSV = {
    "nifty50": "https://nsearchives.nseindia.com/content/indices/ind_nifty50list.csv",
    "nifty100": "https://nsearchives.nseindia.com/content/indices/ind_nifty100list.csv",
    "nifty500": "https://nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
}
_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

# Fallback if NSE is unreachable — the current NIFTY 50 (approx). Better to
# screen a known-good large-cap set than to crash.
_FALLBACK_NIFTY50 = (
    "RELIANCE", "TCS", "HDFCBANK", "ICICIBANK", "INFY", "ITC", "LT", "SBIN",
    "BHARTIARTL", "KOTAKBANK", "HINDUNILVR", "AXISBANK", "BAJFINANCE", "MARUTI",
    "ASIANPAINT", "SUNPHARMA", "TITAN", "NESTLEIND", "ULTRACEMCO", "WIPRO",
    "ONGC", "NTPC", "POWERGRID", "M&M", "TATAMOTORS", "TATASTEEL", "JSWSTEEL",
    "HCLTECH", "TECHM", "ADANIENT", "ADANIPORTS", "COALINDIA", "GRASIM",
    "HDFCLIFE", "SBILIFE", "BAJAJFINSV", "BAJAJ-AUTO", "EICHERMOT", "HEROMOTOCO",
    "DRREDDY", "CIPLA", "DIVISLAB", "BRITANNIA", "TATACONSUM", "APOLLOHOSP",
    "INDUSINDBK", "HINDALCO", "BPCL", "UPL", "SHRIRAMFIN",
)

CRORE = 1e7  # 1 crore = 10,000,000 rupees


def fetch_constituents(universe: str) -> list[str]:
    """Download the index constituent symbols from NSE; fall back to NIFTY 50."""
    url = _NSE_CSV.get(universe)
    if url is None:
        raise ValueError(f"Unknown universe '{universe}'. Choose from {list(_NSE_CSV)}.")
    try:
        resp = requests.get(url, headers={"User-Agent": _UA}, timeout=20)
        resp.raise_for_status()
        df = pd.read_csv(io.StringIO(resp.text))
        symbols = [str(s).strip().upper() for s in df["Symbol"].dropna()]
        if symbols:
            log.info("Fetched %d constituents for %s from NSE.", len(symbols), universe)
            return symbols
        raise ValueError("empty symbol column")
    except Exception as e:
        log.warning("Could not fetch %s from NSE (%s). Falling back to NIFTY 50 list.",
                    universe, e)
        return list(_FALLBACK_NIFTY50)


def _provider(use_synthetic: bool):
    if use_synthetic:
        return SyntheticHistoricalProvider()
    try:
        return GrowwHistoricalProvider()
    except Exception as e:
        log.warning("Groww historical unavailable (%s); using synthetic data. "
                    "Results will be meaningless — for smoke-testing only.", e)
        return SyntheticHistoricalProvider()


def score_symbol(df: pd.DataFrame, lookback: int) -> Optional[dict]:
    """Compute liquidity + momentum metrics from a candle DataFrame."""
    if df is None or df.empty or len(df) < max(20, lookback // 2):
        return None
    window = df.tail(lookback)
    if "volume" not in window or window["volume"].fillna(0).sum() <= 0:
        return None
    turnover_cr = float((window["close"] * window["volume"]).mean() / CRORE)
    first, last = float(window["close"].iloc[0]), float(window["close"].iloc[-1])
    if first <= 0:
        return None
    momentum_pct = (last / first - 1) * 100
    # Annualized volatility of daily returns — a rough risk gauge for the table.
    daily_ret = window["close"].pct_change().dropna()
    vol_pct = float(daily_ret.std() * (252 ** 0.5) * 100) if len(daily_ret) > 1 else 0.0
    return {
        "last_price": round(last, 2),
        "avg_turnover_cr": round(turnover_cr, 1),
        "momentum_pct": round(momentum_pct, 2),
        "ann_vol_pct": round(vol_pct, 1),
        "bars": len(window),
    }


def build(universe: str, top: int, lookback: int, min_turnover_cr: float,
          use_synthetic: bool) -> pd.DataFrame:
    symbols = fetch_constituents(universe)
    provider = _provider(use_synthetic)
    fetch_days = lookback + 15  # small buffer for warmup/holidays

    print(f"Scoring {len(symbols)} symbols from {universe} "
          f"(lookback {lookback}d, min turnover ₹{min_turnover_cr}cr)...")
    rows = []
    for i, sym in enumerate(symbols, 1):
        try:
            df = provider.get_candles(sym, interval="1d", days=fetch_days)
        except Exception as e:
            log.debug("skip %s: %s", sym, e)
            continue
        metrics = score_symbol(df, lookback)
        if metrics is None:
            continue
        metrics["symbol"] = sym
        rows.append(metrics)
        if i % 20 == 0:
            print(f"  ...{i}/{len(symbols)} scored")

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows)
    df["liquid"] = df["avg_turnover_cr"] >= min_turnover_cr
    liquid = df[df["liquid"]].copy()
    print(f"\n{len(liquid)}/{len(df)} symbols passed the ₹{min_turnover_cr}cr liquidity floor.")
    # Liquidity filter first, then rank survivors by momentum (highest first).
    ranked = liquid.sort_values("momentum_pct", ascending=False).reset_index(drop=True)
    return ranked


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build a data-driven watchlist for Indian equities.")
    parser.add_argument("--universe", choices=list(_NSE_CSV), default="nifty100")
    parser.add_argument("--top", type=int, default=10, help="Final watchlist size.")
    parser.add_argument("--lookback-days", type=int, default=90,
                        help="Trailing window for momentum + liquidity.")
    parser.add_argument("--min-turnover-cr", type=float, default=50.0,
                        help="Minimum average daily traded value, in ₹ crore.")
    parser.add_argument("--synthetic", action="store_true",
                        help="Use synthetic data (offline smoke test; results meaningless).")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")

    ranked = build(args.universe, args.top, args.lookback_days,
                   args.min_turnover_cr, args.synthetic)
    if ranked.empty:
        print("No symbols scored — check connectivity/credentials, or try --synthetic.")
        return 1

    top = ranked.head(args.top)
    cols = ["symbol", "last_price", "avg_turnover_cr", "momentum_pct", "ann_vol_pct"]
    print(f"\n=== Top {len(top)} by momentum (liquidity-filtered) ===")
    print(top[cols].to_string(index=False))

    out_path = SETTINGS.logs_dir / "watchlist_screen.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ranked.to_csv(out_path, index=False)
    print(f"\nFull ranked list saved to {out_path}")

    syms = top["symbol"].tolist()
    print("\nPaste-ready for config/settings.py:\n")
    print("    watchlist: tuple[str, ...] = (")
    for s in syms:
        print(f'        "{s}",')
    print("    )")
    print("\nReminder: review these before trading. Momentum is backward-looking.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

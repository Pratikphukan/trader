"""Build a liquidity-filtered, momentum-ranked US stock watchlist.

The screen uses Massive EOD history already stored by ``trader.us_tracker``.
Because no documented complete Groww US symbol export is available, exact
Groww filtering requires a user-supplied CSV. Without it, the caller must
explicitly opt into the broad Massive universe and the output is labeled
unverified for Groww.

Examples:
    python -m scripts.build_us_watchlist --groww-symbols data/us_tracker/groww_us_symbols.csv
    python -m scripts.build_us_watchlist --allow-unverified --backfill-history
"""

from __future__ import annotations

import argparse
import logging
import math
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from config.settings import SETTINGS
from trader.us_tracker.providers.massive import MassiveProvider
from trader.us_tracker.storage import TrackerStore


log = logging.getLogger("build_us_watchlist")
DEFAULT_GROWW_SYMBOLS = Path("data/us_tracker/groww_us_symbols.csv")


def read_symbol_file(path: Path) -> set[str]:
    """Read a one-symbol-per-row CSV with a ``symbol`` or ``ticker`` column."""
    if not path.is_file():
        raise FileNotFoundError(f"Groww symbol CSV not found: {path}")
    frame = pd.read_csv(path, dtype=str)
    columns = {str(column).strip().lower(): column for column in frame.columns}
    column = columns.get("symbol") or columns.get("ticker")
    if column is None:
        raise ValueError(f"{path} must have a 'symbol' or 'ticker' column.")
    symbols = {
        value.strip().upper()
        for value in frame[column].dropna().tolist()
        if value.strip()
    }
    if not symbols:
        raise ValueError(f"No symbols found in {path}.")
    return symbols


def _history_bounds(latest: date, lookback_bars: int) -> date:
    # Calendar buffer for weekends, US holidays, and symbols without a bar.
    return latest - timedelta(days=math.ceil(lookback_bars * 7 / 5) + 14)


def refresh_latest_session(store: TrackerStore, provider: MassiveProvider) -> date:
    """Find and save the latest completed US session available from Massive."""
    candidate = datetime.now(ZoneInfo("America/New_York")).date() - timedelta(days=1)
    for _ in range(10):
        bars = provider.fetch_daily_bars(candidate)
        if bars:
            store.save_snapshot(candidate, bars)
            return candidate
        candidate -= timedelta(days=1)
    raise RuntimeError("Massive returned no grouped bars for the last 10 calendar days.")


def backfill_history(
    store: TrackerStore,
    provider: MassiveProvider,
    *,
    latest: date,
    lookback_bars: int,
) -> int:
    """Backfill missing weekday grouped bars into SQLite, respecting API pacing."""
    start = _history_bounds(latest, lookback_bars)
    with sqlite3.connect(store.path) as connection:
        existing = {
            date.fromisoformat(row[0])
            for row in connection.execute(
                "SELECT DISTINCT session_date FROM snapshots "
                "WHERE session_date >= ? AND session_date <= ?",
                (start.isoformat(), latest.isoformat()),
            )
        }
    missing_dates = [
        start + timedelta(days=offset)
        for offset in range((latest - start).days + 1)
        if (start + timedelta(days=offset)).weekday() < 5
        and (start + timedelta(days=offset)) not in existing
    ]
    interval = provider.min_request_interval
    estimate = len(missing_dates) * interval / 60
    print(
        f"Backfilling {len(missing_dates)} weekday dates; estimated provider wait "
        f"at current pacing: about {estimate:.0f} minutes."
    )
    saved = 0
    for index, session_date in enumerate(missing_dates, 1):
        bars = provider.fetch_daily_bars(session_date)
        if bars:  # Empty weekday responses are normally US market holidays.
            store.save_snapshot(session_date, bars)
            saved += 1
        if index % 10 == 0 or index == len(missing_dates):
            print(f"  checked {index}/{len(missing_dates)} dates; saved {saved} sessions")
    return saved


def score_symbol(frame: pd.DataFrame, lookback_bars: int) -> dict[str, float | int] | None:
    if frame.empty:
        return None
    window = frame.sort_values("session_date").tail(lookback_bars)
    window = window.dropna(subset=["close", "volume"])
    if len(window) < max(20, lookback_bars // 2):
        return None
    if (window["close"] <= 0).any() or window["volume"].fillna(0).sum() <= 0:
        return None

    first, last = float(window["close"].iloc[0]), float(window["close"].iloc[-1])
    avg_dollar_volume = float((window["close"] * window["volume"]).mean())
    daily_returns = window["close"].pct_change().dropna()
    annualized_volatility = (
        float(daily_returns.std() * math.sqrt(252) * 100)
        if len(daily_returns) > 1
        else 0.0
    )
    return {
        "last_price_usd": round(last, 2),
        "avg_daily_dollar_volume": round(avg_dollar_volume, 0),
        "momentum_pct": round((last / first - 1) * 100, 2),
        "annualized_volatility_pct": round(annualized_volatility, 1),
        "bars": int(len(window)),
    }


def build(
    *,
    top: int,
    lookback_bars: int,
    min_dollar_volume: float,
    groww_symbols_path: Path,
    allow_unverified: bool,
    backfill: bool,
    db_path: str = "data/us_tracker/tracker.sqlite3",
) -> tuple[pd.DataFrame, str]:
    store = TrackerStore(db_path)
    catalog_rows = store.active_catalog()
    if not catalog_rows:
        raise RuntimeError("US catalog is empty. Run `python -m trader.us_tracker refresh` first.")
    catalog = {str(row["symbol"]).upper(): row for row in catalog_rows}

    if groww_symbols_path.is_file():
        requested_symbols = read_symbol_file(groww_symbols_path)
        unmatched = requested_symbols - set(catalog)
        symbols = sorted(requested_symbols & set(catalog))
        membership_label = "user-supplied Groww list"
        print(
            f"Groww-list filter: {len(symbols)} symbols matched Massive; "
            f"{len(unmatched)} were absent from its active catalog."
        )
        if not symbols:
            raise RuntimeError("No symbols in the Groww list matched the active US catalog.")
    elif allow_unverified:
        symbols = sorted(catalog)
        membership_label = "unverified broad US universe"
        print("Groww membership is unverified; screening the broad Massive US catalog.")
    else:
        raise FileNotFoundError(
            f"{groww_symbols_path} is missing. Add a CSV with a 'symbol' column from a "
            "Groww-verified list, or pass --allow-unverified to screen the broad US market."
        )

    provider = MassiveProvider()
    latest = refresh_latest_session(store, provider)
    if backfill:
        backfill_history(
            store,
            provider,
            latest=latest,
            lookback_bars=lookback_bars,
        )

    start = _history_bounds(latest, lookback_bars)
    with sqlite3.connect(store.path) as connection:
        history = pd.read_sql_query(
            """SELECT s.session_date, s.symbol, s.close, s.volume
               FROM snapshots s
               WHERE s.session_date >= ? AND s.session_date <= ?
                 AND s.status='available'""",
            connection,
            params=(start.isoformat(), latest.isoformat()),
        )
    if history.empty:
        raise RuntimeError("No daily history found. Run the US tracker refresh first.")
    history["symbol"] = history["symbol"].str.upper()
    history["session_date"] = pd.to_datetime(history["session_date"])
    history = history[history["symbol"].isin(symbols)]

    rows: list[dict[str, object]] = []
    for symbol, frame in history.groupby("symbol", sort=False):
        metrics = score_symbol(frame, lookback_bars)
        if metrics is None or metrics["avg_daily_dollar_volume"] < min_dollar_volume:
            continue
        item = catalog[symbol]
        rows.append(
            {
                "symbol": symbol,
                "name": item.get("name", ""),
                **metrics,
                "groww_membership": membership_label,
            }
        )

    if not rows:
        available_sessions = history["session_date"].nunique()
        raise RuntimeError(
            f"No symbols passed the screen. History has {available_sessions} sessions; "
            f"the screen requires at least {max(20, lookback_bars // 2)} bars per symbol. "
            "Run with --backfill-history or lower --lookback-bars / --min-dollar-volume."
        )

    ranked = pd.DataFrame(rows)
    ranked = ranked.sort_values(
        "momentum_pct", ascending=False, kind="stable"
    ).reset_index(drop=True)
    ranked.insert(0, "rank", range(1, len(ranked) + 1))
    ranked.attrs["top"] = top
    return ranked, membership_label


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Screen US stocks by average dollar volume, then rank by trailing momentum."
    )
    parser.add_argument("--top", type=int, default=20, help="Number of symbols in the paste-ready list.")
    parser.add_argument("--lookback-bars", type=int, default=90, help="Daily bars for momentum and liquidity.")
    parser.add_argument(
        "--min-dollar-volume",
        type=float,
        default=5_000_000,
        help="Minimum average daily dollar volume (USD).",
    )
    parser.add_argument(
        "--groww-symbols",
        type=Path,
        default=DEFAULT_GROWW_SYMBOLS,
        help="CSV of Groww-verified symbols; expected column: symbol.",
    )
    parser.add_argument(
        "--allow-unverified",
        action="store_true",
        help="Use all Massive US symbols if no Groww symbol CSV is available.",
    )
    parser.add_argument(
        "--backfill-history",
        action="store_true",
        help="Fetch missing grouped daily bars; free API pacing can take several minutes.",
    )
    args = parser.parse_args(argv)
    if args.top <= 0 or args.lookback_bars <= 0 or args.min_dollar_volume < 0:
        parser.error("--top and --lookback-bars must be positive; dollar volume cannot be negative.")

    logging.basicConfig(level=logging.INFO, format="%(levelname)-7s %(message)s")
    try:
        ranked, membership_label = build(
            top=args.top,
            lookback_bars=args.lookback_bars,
            min_dollar_volume=args.min_dollar_volume,
            groww_symbols_path=args.groww_symbols,
            allow_unverified=args.allow_unverified,
            backfill=args.backfill_history,
        )
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    out_path = SETTINGS.logs_dir / "us_watchlist_screen.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ranked.to_csv(out_path, index=False)
    top = ranked.head(args.top)
    print(f"\n=== Top {len(top)} by momentum after liquidity filter ===")
    print(
        top[["symbol", "name", "last_price_usd", "avg_daily_dollar_volume", "momentum_pct", "annualized_volatility_pct"]]
        .to_string(index=False)
    )
    print(f"\nFull ranked list ({membership_label}) saved to {out_path}")
    print("\nPaste-ready ticker tuple:\n")
    print("    watchlist: tuple[str, ...] = (")
    for symbol in top["symbol"]:
        print(f'        "{symbol}",')
    print("    )")
    print("\nThis is a historical screen, not a prediction or trade instruction.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


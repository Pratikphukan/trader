"""Local read-only dashboard for browsing stored US indicator history."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

# Streamlit Cloud may start with the app directory as the import root. Add the
# repository root so the dashboard can import the us_invest package reliably.
REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from us_invest import store

DISPLAY_NAMES = {
    "date": "Date",
    "symbol": "Symbol",
    "close": "Close ($)",
    "sma50": "SMA 50 ($)",
    "sma200": "SMA 200 ($)",
    "rsi14": "RSI 14",
    "macd": "MACD",
    "macd_signal": "MACD signal",
    "volume_ratio": "Volume ratio",
    "beta": "Beta",
    "drawdown_60d": "Drawdown 60d (%)",
    "volatility_20d": "Volatility 20d (%)",
    "fwd_pe": "Forward P/E",
    "target_price": "Target price ($)",
}
NUMERIC_COLUMNS = tuple(name for name in DISPLAY_NAMES if name not in {"date", "symbol"})


def get_database_url() -> str:
    """Read the DB URL from local environment or server-side Streamlit secrets."""
    environment_url = os.getenv("SUPABASE_DB_URL", "").strip()
    try:
        cloud_url = str(st.secrets.get("SUPABASE_DB_URL", "")).strip()
    except Exception:
        cloud_url = ""
    return environment_url or cloud_url


def _close_connection(conn: Any) -> None:
    try:
        conn.close()
    except Exception:
        pass


def load_symbols(database_url: str) -> list[str]:
    if not database_url or not database_url.strip():
        raise store.StoreError("SUPABASE_DB_URL is not set")
    conn = store.connect(database_url)
    try:
        return store.list_symbols(conn)
    finally:
        _close_connection(conn)


def load_history(database_url: str, symbol: str) -> list[dict[str, Any]]:
    if not database_url or not database_url.strip():
        raise store.StoreError("SUPABASE_DB_URL is not set")
    if not symbol or not symbol.strip():
        return []
    conn = store.connect(database_url)
    try:
        return store.read_recent(conn, [symbol.strip().upper()], days=store.HISTORY_ROWS)
    finally:
        _close_connection(conn)


def _display_frame(rows: list[dict[str, Any]]) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    if frame.empty:
        return frame
    frame = frame.rename(columns=DISPLAY_NAMES)
    for field in NUMERIC_COLUMNS:
        name = DISPLAY_NAMES[field]
        if name in frame:
            frame[name] = pd.to_numeric(frame[name], errors="coerce")
    return frame


def _line_chart(frame: pd.DataFrame, columns: list[str]) -> None:
    """Plot available values in date order without filling missing observations."""
    chart = frame[["Date", *[column for column in columns if column in frame]]].copy()
    chart["Date"] = pd.to_datetime(chart["Date"], errors="coerce")
    chart = chart.dropna(subset=["Date"]).sort_values("Date").set_index("Date")
    chart = chart.dropna(axis=1, how="all").dropna(how="all")
    if chart.empty:
        st.info("No stored data is available for this chart.")
        return
    # A line needs at least two observations. Show isolated values explicitly
    # until more history has been collected.
    single_columns = [column for column in chart if chart[column].count() == 1]
    for column in single_columns:
        observation = chart[column].dropna()
        st.metric(column, f"{observation.iloc[0]:,.2f}")
        st.caption(f"Stored value on {observation.index[0]:%Y-%m-%d}")
    chart = chart.drop(columns=single_columns).dropna(how="all")
    if not chart.empty:
        st.line_chart(chart)


def _show_charts(frame: pd.DataFrame) -> None:
    st.subheader("Price and moving averages")
    _line_chart(frame, ["Close ($)", "SMA 50 ($)", "SMA 200 ($)"])
    st.subheader("RSI 14")
    _line_chart(frame, ["RSI 14"])
    st.subheader("MACD")
    _line_chart(frame, ["MACD", "MACD signal"])
    st.subheader("Additional indicator")
    indicator = st.selectbox(
        "Indicator",
        ["Volume ratio", "Beta", "Drawdown 60d (%)", "Volatility 20d (%)",
         "Forward P/E", "Target price ($)"],
    )
    _line_chart(frame, [indicator])


def main() -> None:
    st.set_page_config(page_title="US indicator history", layout="wide")
    load_dotenv()
    st.title("US stock indicator history")
    st.caption("Read-only view of the latest stored data. Select a symbol, then sort by any column header.")

    database_url = get_database_url()
    if not database_url:
        st.info("Set SUPABASE_DB_URL to your Supabase Session pooler URL, then reload this page.")
        return

    try:
        symbols = load_symbols(database_url)
    except store.StoreError as exc:
        st.error(str(exc))
        return
    if not symbols:
        st.info("No indicator history is available yet.")
        return

    symbol = st.selectbox("Stock", symbols)
    try:
        rows = load_history(database_url, symbol)
    except store.StoreError as exc:
        st.error(str(exc))
        return
    if not rows:
        st.info(f"No saved rows for {symbol}.")
        return

    frame = _display_frame(rows)
    st.subheader(symbol)
    st.caption(f"{len(frame)} latest stored market dates (maximum {store.HISTORY_ROWS}).")
    charts, table = st.tabs(["Charts", "Data table"])
    with charts:
        _show_charts(frame)
    with table:
        st.dataframe(frame, height=600, hide_index=True)


if __name__ == "__main__":
    main()

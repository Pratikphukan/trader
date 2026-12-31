"""Local read-only dashboard for browsing stored US indicator history."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import altair as alt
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
COMPARE_MEASURES = ("RSI 14", "Volume ratio", "Drawdown 60d (%)", "Volatility 20d (%)")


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


def _chart_data(frame: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    """Prepare dated observations, splitting each series at missing stored values."""
    fields = ["Date", "Series", "Value", "Segment"]
    if "Date" not in frame:
        return pd.DataFrame(columns=fields)
    ordered = frame.copy()
    ordered["Date"] = pd.to_datetime(ordered["Date"], format="mixed", errors="coerce")
    ordered = ordered.dropna(subset=["Date"]).sort_values("Date").reset_index(drop=True)
    parts = []
    for column in columns:
        if column not in ordered:
            continue
        values = pd.to_numeric(ordered[column], errors="coerce")
        part = pd.DataFrame({
            "Date": ordered["Date"],
            "Series": column,
            "Value": values,
            "Segment": values.isna().cumsum(),
        }).dropna(subset=["Value"])
        if not part.empty:
            parts.append(part)
    return pd.concat(parts, ignore_index=True)[fields] if parts else pd.DataFrame(columns=fields)


def _build_chart(data: pd.DataFrame, *, rsi: bool = False) -> alt.LayerChart | alt.Chart:
    """Build a chart from nonempty prepared observations."""
    first = data["Date"].min().isoformat()
    last = data["Date"].max().isoformat()
    axis = alt.Axis(format="%d %b %Y", tickCount=6)
    domain = [first, last]
    if first == last:
        day = pd.Timestamp(first)
        tick = alt.DateTime(year=day.year, month=day.month, date=day.day)
        axis = alt.Axis(format="%d %b %Y", values=[tick])
        domain = [tick, tick]
    y_scale = alt.Scale(domain=[0, 100], nice=False) if rsi else alt.Scale()
    chart = alt.Chart(data).mark_line(point=True).encode(
        x=alt.X("Date:T", scale=alt.Scale(domain=domain, nice=False), axis=axis),
        y=alt.Y("Value:Q", scale=y_scale, title="RSI 14" if rsi else "Value"),
        color=alt.Color("Series:N", title="Indicator"),
        detail=[alt.Detail("Series:N", title=None), alt.Detail("Segment:N", title=None)],
        order=alt.Order("Date:T"),
        tooltip=[
            alt.Tooltip("Date:T", format="%Y-%m-%d"),
            alt.Tooltip("Series:N"),
            alt.Tooltip("Value:Q", format=",.2f"),
        ],
    )
    if rsi:
        rules = alt.Chart(pd.DataFrame({"Level": [30, 70]})).mark_rule(
            color="gray", strokeDash=[4, 4]
        ).encode(y=alt.Y("Level:Q", scale=alt.Scale(domain=[0, 100], nice=False)))
        chart = chart + rules
    return chart.properties(width="container", height=260)


def _line_chart(frame: pd.DataFrame, columns: list[str], *, rsi: bool = False) -> None:
    data = _chart_data(frame, columns)
    if data.empty:
        st.info("No stored data is available for this chart.")
        return
    st.altair_chart(_build_chart(data, rsi=rsi))


def _compare_frame(
    frames: dict[str, pd.DataFrame], measure: str
) -> tuple[pd.DataFrame, list[str]]:
    """Align each stock's observations by date without filling missing values."""
    parts = []
    missing = []
    for symbol, frame in frames.items():
        if "Date" not in frame or measure not in frame:
            missing.append(symbol)
            continue
        part = frame[["Date", measure]].copy()
        part["Date"] = pd.to_datetime(part["Date"], format="mixed", errors="coerce")
        part[measure] = pd.to_numeric(part[measure], errors="coerce")
        part = part.dropna(subset=["Date"])
        if part[measure].notna().sum() == 0:
            missing.append(symbol)
            continue
        parts.append(part.rename(columns={measure: symbol}))
    if not parts:
        return pd.DataFrame(columns=["Date"]), missing
    merged = parts[0]
    for part in parts[1:]:
        merged = merged.merge(part, on="Date", how="outer", validate="one_to_one")
    return merged.sort_values("Date").reset_index(drop=True), missing


def _show_compare(database_url: str, symbols: list[str]) -> None:
    selected = st.multiselect("Stocks to compare", symbols, max_selections=3)
    measure = st.selectbox("Measure to compare", COMPARE_MEASURES)
    if len(selected) < 2:
        st.info("Pick at least 2 stocks to compare.")
        return
    try:
        frames = {
            symbol: _display_frame(load_history(database_url, symbol)) for symbol in selected
        }
    except store.StoreError as exc:
        st.error(str(exc))
        return
    frame, missing = _compare_frame(frames, measure)
    if missing:
        st.info(f"No stored {measure} data for: {', '.join(missing)}.")
    _line_chart(frame, [symbol for symbol in selected if symbol not in missing], rsi=measure == "RSI 14")


def _show_charts(frame: pd.DataFrame) -> None:
    st.subheader("Price and moving averages")
    _line_chart(frame, ["Close ($)", "SMA 50 ($)", "SMA 200 ($)"])
    st.subheader("RSI 14")
    _line_chart(frame, ["RSI 14"], rsi=True)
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
    view = st.sidebar.radio("View", ["Indicator history", "Financial health"])
    st.title("US stock indicator history" if view == "Indicator history" else "US stock dashboard")
    if view == "Indicator history":
        st.caption("Read-only view of the latest stored data. Select a symbol, then sort by any column header.")

    database_url = get_database_url()
    if not database_url:
        st.info("Set SUPABASE_DB_URL to your Supabase Session pooler URL, then reload this page.")
        return

    if view == "Financial health":
        from us_invest.financial_view import show_financial_health

        show_financial_health(database_url)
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
    charts, table, compare = st.tabs(["Charts", "Data table", "Compare"])
    frame = None
    error = None
    with charts:
        try:
            rows = load_history(database_url, symbol)
        except store.StoreError as exc:
            error = str(exc)
        else:
            if rows:
                frame = _display_frame(rows)
        if error:
            st.error(error)
        elif frame is None:
            st.info(f"No saved rows for {symbol}.")
        else:
            st.subheader(symbol)
            st.caption(f"{len(frame)} latest stored market dates (maximum {store.HISTORY_ROWS}).")
            _show_charts(frame)
    with table:
        if error:
            st.error(error)
        elif frame is None:
            st.info(f"No saved rows for {symbol}.")
        else:
            st.dataframe(frame, height=600, hide_index=True)
    with compare:
        _show_compare(database_url, symbols)


if __name__ == "__main__":
    main()

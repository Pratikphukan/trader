"""Rank a US stock universe by liquidity and momentum. Research only; never trades.

Scoring and ranking are pure so they can be tested without a network.
"""
from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

import pandas as pd

MISSING = "data missing"
LIQUID_NOTE = "below liquidity floor"
BUDGET_NOTE = "price above budget"

_UNIVERSE_URLS = {
    "sp500": "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
    "nasdaq100": "https://en.wikipedia.org/wiki/Nasdaq-100",
}
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

# Used only when the constituent list cannot be fetched.
FALLBACK_UNIVERSE = (
    "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "AVGO", "TSLA", "BRK-B", "JPM",
    "LLY", "V", "UNH", "XOM", "MA", "COST", "HD", "PG", "JNJ", "ORCL",
    "NFLX", "BAC", "ABBV", "CRM", "WMT", "KO", "CVX", "AMD", "MRK", "PEP",
    "ADBE", "TMO", "CSCO", "ACN", "LIN", "MCD", "ABT", "WFC", "DIS", "GE",
    "QCOM", "INTU", "TXN", "IBM", "CAT", "AMGN", "MU", "UBER", "GS", "NOW",
)


@dataclass(frozen=True)
class Score:
    symbol: str
    last_price: float
    avg_traded_value_musd: float
    momentum_pct: float
    return_6m_pct: float | None
    volatility_pct: float | None
    from_200d_pct: float | None


@dataclass(frozen=True)
class RankedRow:
    rank: int | None
    score: Score
    liquid: bool
    note: str


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def score_symbol(symbol: str, frame: Any, lookback: int = 90) -> Score | None:
    """Score one stock from a frame with Close and Volume columns, or None if unusable."""
    if frame is None or getattr(frame, "empty", True):
        return None
    if "Close" not in frame or "Volume" not in frame:
        return None
    data = frame[["Close", "Volume"]].dropna(subset=["Close"])
    close_all = data["Close"].astype(float)
    window = data.tail(lookback)
    if len(window) < max(20, lookback // 2):
        return None
    volume = window["Volume"].fillna(0).astype(float)
    if volume.sum() <= 0:
        return None
    close = window["Close"].astype(float)
    first, last = _finite(close.iloc[0]), _finite(close.iloc[-1])
    if first is None or last is None or first <= 0:
        return None

    traded = _finite((close * volume).mean())
    if traded is None:
        return None
    returns = close.pct_change().dropna()
    volatility = _finite(returns.std() * math.sqrt(252) * 100) if len(returns) > 1 else None

    return_6m = None
    if len(close_all) >= 127:
        base = _finite(close_all.iloc[-127])
        if base is not None and base > 0:
            return_6m = (last / base - 1) * 100
    from_200d = None
    if len(close_all) >= 200:
        average = _finite(close_all.iloc[-200:].mean())
        if average is not None and average > 0:
            from_200d = (last / average - 1) * 100

    return Score(
        symbol=symbol,
        last_price=last,
        avg_traded_value_musd=traded / 1e6,
        momentum_pct=(last / first - 1) * 100,
        return_6m_pct=return_6m,
        volatility_pct=volatility,
        from_200d_pct=from_200d,
    )


def rank_symbols(
    scores: Iterable[Score],
    min_traded_value_musd: float,
    budget_usd: float | None = None,
) -> list[RankedRow]:
    """Liquid stocks first, ranked by momentum; non-liquid rows follow, unranked."""
    scores = list(scores)
    liquid = [s for s in scores if s.avg_traded_value_musd >= min_traded_value_musd]
    thin = [s for s in scores if s.avg_traded_value_musd < min_traded_value_musd]
    liquid.sort(key=lambda s: (-s.momentum_pct, s.symbol))
    thin.sort(key=lambda s: (-s.momentum_pct, s.symbol))

    def note(score: Score, is_liquid: bool) -> str:
        parts = []
        if budget_usd is not None and score.last_price > budget_usd:
            parts.append(BUDGET_NOTE)
        if not is_liquid:
            parts.append(LIQUID_NOTE)
        return "; ".join(parts)

    rows = [RankedRow(i, s, True, note(s, True)) for i, s in enumerate(liquid, 1)]
    rows += [RankedRow(None, s, False, note(s, False)) for s in thin]
    return rows


# --- universe -------------------------------------------------------------------------

def _fetch_html(url: str) -> str:
    import requests

    response = requests.get(url, headers={"User-Agent": _USER_AGENT}, timeout=20)
    response.raise_for_status()
    return response.text


def _clean_symbol(raw: Any) -> str:
    return str(raw).strip().upper().replace(".", "-")


def fetch_universe(
    name: str,
    fetch_html: Callable[[str], str] = _fetch_html,
) -> tuple[list[str], bool]:
    """Return (symbols, used_fallback). Unknown names raise ValueError."""
    url = _UNIVERSE_URLS.get(name)
    if url is None:
        raise ValueError(f"Unknown universe '{name}'. Choose from {sorted(_UNIVERSE_URLS)}.")
    try:
        tables = pd.read_html(io.StringIO(fetch_html(url)))
        for table in tables:
            for column in ("Symbol", "Ticker"):
                if column in table.columns:
                    symbols = [_clean_symbol(s) for s in table[column].dropna()]
                    symbols = list(dict.fromkeys(s for s in symbols if s and s != "NAN"))
                    if len(symbols) >= 20:
                        return symbols, False
        raise ValueError("no constituent table found")
    except Exception:
        return list(FALLBACK_UNIVERSE), True


# --- prices ---------------------------------------------------------------------------

def split_download(raw: Any, symbols: list[str]) -> dict[str, Any]:
    """Split a yfinance multi-ticker download into one Close/Volume frame per symbol."""
    if raw is None or getattr(raw, "empty", True):
        return {}
    result: dict[str, Any] = {}
    columns = raw.columns
    if isinstance(columns, pd.MultiIndex):
        available = set(columns.get_level_values(0))
        for symbol in symbols:
            if symbol not in available:
                continue
            sub = raw[symbol]
            if "Close" in sub and "Volume" in sub:
                sub = sub[["Close", "Volume"]].dropna(how="all")
                if not sub.empty:
                    result[symbol] = sub
    elif len(symbols) == 1 and "Close" in columns and "Volume" in columns:
        result[symbols[0]] = raw[["Close", "Volume"]].dropna(how="all")
    return result


def download_prices(
    symbols: list[str],
    download: Callable[..., Any] | None = None,
    chunk_size: int = 100,
) -> dict[str, Any]:
    """Batched daily history, one year. Symbols with no data are simply absent."""
    if download is None:
        import yfinance as yf

        download = yf.download
    frames: dict[str, Any] = {}
    for start in range(0, len(symbols), chunk_size):
        chunk = symbols[start:start + chunk_size]
        try:
            raw = download(
                chunk, period="1y", interval="1d", group_by="ticker",
                auto_adjust=True, progress=False, threads=True,
            )
        except Exception:
            continue
        frames.update(split_download(raw, chunk))
    return frames


# --- output ---------------------------------------------------------------------------

def _num(value: float | None, digits: int = 1) -> float | str:
    return MISSING if value is None else round(value, digits)


def table_rows(rows: list[RankedRow]) -> list[list[Any]]:
    """One list per row, numbers kept numeric; shared by CSV and sheet output."""
    return [
        [
            row.rank if row.rank is not None else "",
            row.score.symbol,
            round(row.score.last_price, 2),
            round(row.score.avg_traded_value_musd, 1),
            round(row.score.momentum_pct, 1),
            _num(row.score.return_6m_pct),
            _num(row.score.volatility_pct),
            _num(row.score.from_200d_pct),
            row.note,
        ]
        for row in rows
    ]


TABLE_HEADER = [
    "rank", "symbol", "last_price", "avg_traded_value_musd", "momentum_pct",
    "return_6m_pct", "volatility_pct", "from_200d_pct", "note",
]

FOOTER = (
    "Momentum looks backward and the universe is today's list, so past winners are "
    "over-represented. This list is for review, not a recommendation. Nothing was traded."
)


def render_table(rows: list[RankedRow], top: int, *, used_fallback: bool, scored: int, total: int) -> str:
    ranked = [r for r in rows if r.rank is not None][:top]
    lines = [f"Scored {scored}/{total} symbols; {sum(r.liquid for r in rows)} passed the liquidity floor."]
    if used_fallback:
        lines.append("Constituent list could not be fetched; the built-in fallback list was used.")
    lines.append("")
    lines.append(" | ".join(TABLE_HEADER))
    for values in table_rows(ranked):
        lines.append(" | ".join(str(v) for v in values))
    if not ranked:
        lines.append("No liquid stocks to rank.")
    lines.append("")
    lines.append(FOOTER)
    return "\n".join(lines)


def write_csv(path: Path, rows: list[RankedRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(TABLE_HEADER)
        writer.writerows(table_rows(rows))

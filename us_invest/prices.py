"""Fetch a few prices with yfinance (free, no account)."""

from __future__ import annotations

from us_invest.plan import Quote


def fetch_quotes(symbols: list[str]) -> dict[str, Quote]:
    try:
        import yfinance as yf
    except ImportError as exc:  # pragma: no cover
        raise RuntimeError("yfinance is not installed. Run: pip install -r requirements.txt") from exc

    quotes: dict[str, Quote] = {}
    missing: list[str] = []
    for symbol in symbols:
        history = yf.Ticker(symbol).history(period="1mo", auto_adjust=False)["Close"].dropna()
        if history.empty:
            missing.append(symbol)
            continue
        last = float(history.iloc[-1])
        week = None
        if len(history) > 5:
            week = (last / float(history.iloc[-6]) - 1) * 100
        quotes[symbol] = Quote(price=last, week_change_pct=week)
    if missing:
        raise RuntimeError(f"No price data for: {', '.join(missing)}")
    return quotes

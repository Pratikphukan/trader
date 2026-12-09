"""Pure history rules for daily US portfolio reports."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from statistics import median
from typing import Iterable


class Flag(str):
    """A printable flag that remains string-compatible with existing callers."""

    def __new__(cls, key: str, text: str):
        instance = super().__new__(cls, text)
        instance.key = key
        return instance

    @property
    def text(self) -> str:
        return str(self)


@dataclass(frozen=True)
class FlagChanges:
    new: tuple[Flag, ...] = ()
    continuing: tuple[Flag, ...] = ()
    cleared: tuple[Flag, ...] = ()


@dataclass(frozen=True)
class PEStatus:
    text: str
    is_high: bool = False


def diff_flags(previous_keys: Iterable[str | Flag], current_flags: Iterable[Flag]) -> FlagChanges:
    """Group flags by stable key; changed text does not create a new flag."""
    previous_values = list(previous_keys)
    previous = {
        value.key: value if isinstance(value, Flag) else Flag(value, value)
        for value in previous_values
    }
    current = {flag.key: flag for flag in current_flags if flag.key != "nothing_needs_attention"}
    return FlagChanges(
        new=tuple(current[key] for key in sorted(current.keys() - previous.keys())),
        continuing=tuple(current[key] for key in sorted(current.keys() & previous.keys())),
        cleared=tuple(previous[key] for key in sorted(previous.keys() - current.keys())),
    )


def pe_status(
    symbol: str,
    forward_pe: float | None,
    is_etf: bool,
    history: Iterable[dict],
    *,
    today: date,
    minimum_days: int = 60,
    above_median_pct: float = 30.0,
) -> PEStatus:
    if is_etf:
        return PEStatus("not applicable (ETF)")
    if forward_pe is None or forward_pe <= 0:
        return PEStatus("data missing")
    cutoff = today - timedelta(days=365)
    observations: dict[date, float] = {}
    for row in history:
        if str(row.get("symbol", "")).upper() != symbol.upper():
            continue
        try:
            row_date = date.fromisoformat(str(row.get("date", ""))[:10])
            value = float(row.get("forward_pe"))
        except (TypeError, ValueError):
            continue
        if cutoff <= row_date < today and value > 0:
            observations[row_date] = value
    count = len(observations)
    if count < minimum_days:
        return PEStatus(f"building history ({count} days)")
    midpoint = median(observations.values())
    is_high = forward_pe > midpoint * (1 + above_median_pct / 100)
    if is_high:
        return PEStatus(f"{forward_pe:.1f}, {((forward_pe / midpoint) - 1) * 100:.0f}% above 365-day median {midpoint:.1f}", True)
    return PEStatus(f"within range (365-day median {midpoint:.1f})")


def look_through_weights(
    direct_weights_pct: dict[str, float],
    etf_holdings: dict[str, dict[str, float] | None],
) -> dict[str, float | None]:
    """Return direct plus known ETF exposure, or None when an ETF is unavailable."""
    result = {symbol: float(weight) for symbol, weight in direct_weights_pct.items()}
    incomplete = False
    for etf, holdings in etf_holdings.items():
        etf_weight = direct_weights_pct.get(etf, 0.0)
        if etf_weight <= 0:
            continue
        if not holdings:
            incomplete = True
            continue
        for symbol, weight_pct in holdings.items():
            result[symbol] = result.get(symbol, 0.0) + etf_weight * float(weight_pct) / 100
    if incomplete:
        etfs = set(etf_holdings)
        return {symbol: (value if symbol in etfs else None) for symbol, value in result.items()}
    return result

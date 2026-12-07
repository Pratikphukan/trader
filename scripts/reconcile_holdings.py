"""Compare a saved Groww holdings snapshot with the bot's persisted state.

This command is offline and read-only: it does not call Groww or write either
input file. Risk-limit comparisons are account-level reference checks; they do
not prove that the bot itself violated a limit.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from config.settings import SETTINGS


_UNIT_FACTORS = {
    "": 1.0,
    "rupee": 1.0,
    "rupees": 1.0,
    "inr": 1.0,
    "thousand": 1_000.0,
    "thousands": 1_000.0,
    "k": 1_000.0,
    "lakh": 100_000.0,
    "lakhs": 100_000.0,
    "lac": 100_000.0,
    "lacs": 100_000.0,
    "l": 100_000.0,
    "crore": 10_000_000.0,
    "crores": 10_000_000.0,
    "cr": 10_000_000.0,
    "million": 1_000_000.0,
    "millions": 1_000_000.0,
    "m": 1_000_000.0,
}
_AMOUNT_RE = re.compile(r"^([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*([a-z]*)$", re.IGNORECASE)
_FIELD_ALIASES = {
    "symbol": ("symbol", "trading_symbol", "tradingSymbol", "ticker", "stock_symbol"),
    "quantity": ("quantity", "qty", "net_quantity", "netQuantity", "total_quantity"),
    "average_price": (
        "average_price", "averagePrice", "avg_price", "avgPrice",
        "average_buy_price", "buy_average_price",
    ),
    "invested_value": (
        "invested_value", "investedValue", "investment_value", "investmentValue",
        "invested_amount", "total_invested", "cost_basis", "costBasis",
    ),
}


@dataclass(frozen=True)
class Holding:
    symbol: str
    quantity: float
    average_price: float | None
    invested_value: float


def parse_inr(value: Any) -> float:
    """Parse a rupee amount, including Groww-style strings such as '1.78 Thousands'."""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"expected an INR amount, got {value!r}")
    if isinstance(value, (int, float)):
        amount = float(value)
        if not math.isfinite(amount):
            raise ValueError(f"expected a finite INR amount, got {value!r}")
        return amount
    if not isinstance(value, str):
        raise ValueError(f"expected an INR amount, got {type(value).__name__}")

    text = value.strip().replace(",", "")
    text = text.replace("₹", "")
    text = re.sub(r"^(?:rs\.?|inr)\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*(?:rupees?|inr)$", "", text, flags=re.IGNORECASE).strip()
    match = _AMOUNT_RE.fullmatch(text)
    if not match:
        raise ValueError(f"unrecognized INR amount {value!r}")
    number, unit = match.groups()
    factor = _UNIT_FACTORS.get(unit.lower())
    if factor is None:
        raise ValueError(f"unrecognized INR unit {unit!r} in {value!r}")
    amount = float(number) * factor
    if not math.isfinite(amount):
        raise ValueError(f"expected a finite INR amount, got {value!r}")
    return amount


def _field(row: dict[str, Any], name: str) -> Any:
    normalized = {
        str(key).replace(" ", "").replace("-", "").replace("_", "").lower(): value
        for key, value in row.items()
    }
    for alias in _FIELD_ALIASES[name]:
        key = alias.replace("_", "").lower()
        if key in normalized:
            return normalized[key]
    return None


def _extract_holdings(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        if not all(isinstance(item, dict) for item in payload):
            raise ValueError("holdings must be a list of JSON objects")
        return payload
    if not isinstance(payload, dict):
        raise ValueError("snapshot must be a JSON object or a list of holdings")

    if _field(payload, "symbol") is not None:
        return [payload]

    for key in ("holdings", "equity_holdings", "equityHoldings", "data", "payload", "result"):
        if key in payload:
            try:
                return _extract_holdings(payload[key])
            except ValueError:
                continue
    raise ValueError("could not find a holdings list; expected a 'holdings' array")


def _quantity_from_row(row: dict[str, Any], source: str) -> float:
    raw_quantity = _field(row, "quantity")
    if raw_quantity is None:
        raise ValueError(f"{source} row is missing quantity")
    quantity = parse_inr(raw_quantity)
    if quantity < 0:
        raise ValueError(f"{source} quantity cannot be negative")
    return quantity


def _holding_from_row(row: dict[str, Any], source: str) -> Holding:
    raw_symbol = _field(row, "symbol")
    if not isinstance(raw_symbol, str) or not raw_symbol.strip():
        raise ValueError(f"{source} row is missing a symbol")
    symbol = raw_symbol.strip().upper()
    quantity = _quantity_from_row(row, source)

    raw_average = _field(row, "average_price")
    average_price = parse_inr(raw_average) if raw_average is not None else None
    raw_invested = _field(row, "invested_value")
    if raw_invested is not None:
        invested_value = parse_inr(raw_invested)
    elif average_price is not None:
        invested_value = quantity * average_price
    else:
        raise ValueError(
            f"{source} row for {symbol} needs average_price or invested_value"
        )
    if invested_value < 0:
        raise ValueError(f"{source} invested value for {symbol} cannot be negative")
    return Holding(symbol, quantity, average_price, invested_value)


def _aggregate(rows: list[Holding]) -> list[Holding]:
    totals: dict[str, list[float]] = {}
    for holding in rows:
        total = totals.setdefault(holding.symbol, [0.0, 0.0])
        total[0] += holding.quantity
        total[1] += holding.invested_value
    result = []
    for symbol, (quantity, invested_value) in sorted(totals.items()):
        average_price = invested_value / quantity if quantity > 0 else None
        result.append(Holding(symbol, quantity, average_price, invested_value))
    return result


def load_snapshot(path: str | Path) -> list[Holding]:
    """Load a Groww MCP snapshot JSON file and aggregate duplicate symbols."""
    snapshot_path = Path(path)
    try:
        payload = json.loads(snapshot_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read snapshot {snapshot_path}: {exc}") from exc
    rows = _extract_holdings(payload)
    holdings = []
    for index, row in enumerate(rows):
        try:
            quantity = _quantity_from_row(row, "snapshot")
            if quantity == 0:
                continue
            holdings.append(_holding_from_row(row, "snapshot"))
        except ValueError as exc:
            raise ValueError(f"invalid snapshot holding at index {index}: {exc}") from exc
    return _aggregate(holdings)


def load_bot_positions(path: str | Path) -> tuple[list[Holding] | None, str | None]:
    """Load positions from the saved state envelope; return None if absent."""
    state_path = Path(path)
    if not state_path.exists():
        return None, None
    try:
        state = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read bot state {state_path}: {exc}") from exc
    if not isinstance(state, dict):
        raise ValueError("bot state must be a JSON object")
    broker = state.get("broker")
    if not isinstance(broker, dict) or not isinstance(broker.get("positions"), list):
        raise ValueError("bot state is missing broker.positions")
    positions = []
    for index, row in enumerate(broker["positions"]):
        if not isinstance(row, dict):
            continue
        try:
            quantity = _quantity_from_row(row, "bot state")
            if quantity == 0:
                continue
            positions.append(_holding_from_row(row, "bot state"))
        except ValueError as exc:
            raise ValueError(f"invalid bot state position at index {index}: {exc}") from exc
    return _aggregate(positions), state.get("mode")


def compare(account: list[Holding], bot: list[Holding]) -> dict[str, list[Any]]:
    """Categorize symbols and quantity mismatches between account and bot state."""
    account_by_symbol = {holding.symbol: holding for holding in account}
    bot_by_symbol = {holding.symbol: holding for holding in bot}
    account_only = sorted(account_by_symbol.keys() - bot_by_symbol.keys())
    bot_only = sorted(bot_by_symbol.keys() - account_by_symbol.keys())
    quantity_differs = []
    matches = []
    for symbol in sorted(account_by_symbol.keys() & bot_by_symbol.keys()):
        account_qty = account_by_symbol[symbol].quantity
        bot_qty = bot_by_symbol[symbol].quantity
        if not math.isclose(account_qty, bot_qty, rel_tol=0.0, abs_tol=1e-9):
            quantity_differs.append((symbol, account_qty, bot_qty))
        else:
            matches.append(symbol)
    return {
        "account_only": account_only,
        "bot_only": bot_only,
        "quantity_differs": quantity_differs,
        "matches": matches,
    }


def check_limits(
    holdings: list[Holding], limits: Any = SETTINGS.risk
) -> list[str]:
    """Return account-level reference warnings against the bot's configured limits."""
    open_holdings = [holding for holding in holdings if holding.quantity > 0]
    warnings = []
    for holding in open_holdings:
        if holding.invested_value > limits.max_capital_per_position_inr:
            warnings.append(
                f"{holding.symbol}: invested value ₹{holding.invested_value:,.2f} "
                f"exceeds configured per-position reference ₹{limits.max_capital_per_position_inr:,.2f}"
            )
    if len(open_holdings) > limits.max_concurrent_positions:
        warnings.append(
            f"account has {len(open_holdings)} holdings, above configured position-count "
            f"reference {limits.max_concurrent_positions}"
        )
    return warnings


def _print_comparison(result: dict[str, list[Any]]) -> bool:
    has_differences = False
    labels = (
        ("account_only", "Only in Groww account (not tracked by bot)"),
        ("bot_only", "Only in bot state (missing from Groww account)"),
    )
    for key, label in labels:
        values = result[key]
        print(f"{label}: {', '.join(values) if values else 'none'}")
        has_differences |= bool(values)
    differences = result["quantity_differs"]
    if differences:
        has_differences = True
        print("Quantity differences:")
        for symbol, account_qty, bot_qty in differences:
            print(f"  {symbol}: Groww {account_qty:g}, bot {bot_qty:g}")
    else:
        print("Quantity differences: none")
    print(f"Matching positions: {', '.join(result['matches']) if result['matches'] else 'none'}")
    return has_differences


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--snapshot", required=True,
        help="JSON holdings snapshot saved from Groww MCP (canonical holdings array)",
    )
    parser.add_argument(
        "--state",
        help="optional logs/state_<mode>_<strategy>.json bot state file",
    )
    args = parser.parse_args(argv)

    try:
        account = load_snapshot(args.snapshot)
        state_missing = args.state is None
        bot = None
        state_mode = None
        if args.state:
            bot, state_mode = load_bot_positions(args.state)
            state_missing = bot is None
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    print("Groww holdings reconciliation (read-only; no API calls)")
    print(f"Snapshot: {args.snapshot}")
    print(f"Groww holdings: {len(account)}")
    differences = False
    if state_missing:
        print("Bot state: not supplied or not found; account comparison skipped")
    else:
        print(f"Bot state: {args.state} (mode={state_mode or 'unknown'})")
        differences = _print_comparison(compare(account, bot or []))

    print("Risk-limit comparison (account-level reference, not proof of a bot breach):")
    warnings = check_limits(account)
    if warnings:
        for warning in warnings:
            print(f"  WARNING: {warning}")
        differences = True
    else:
        print("  No account holdings exceed the configured reference limits.")

    if differences:
        return 1
    print("No differences or account-level reference warnings found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

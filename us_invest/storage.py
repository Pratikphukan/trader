"""Your settings (YAML, edit by hand) and your holdings (JSON, updated by the tool)."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict
from datetime import date
from pathlib import Path

import yaml

from us_invest.plan import CASH, Settings, validate_targets

DEFAULT_DIR = Path(os.getenv("US_INVEST_DIR", "data/us_invest"))


def load_config(path: Path) -> tuple[dict[str, float], float, Settings]:
    if not path.is_file():
        raise FileNotFoundError(f"{path} not found. Run: python -m us_invest init")
    data = yaml.safe_load(path.read_text()) or {}
    targets = {str(k).upper(): float(v) for k, v in (data.get("targets") or {}).items()}
    validate_targets(targets)
    if CASH not in targets:
        raise ValueError("targets must include a CASH entry (use 0 if you want no cash reserve).")
    settings = Settings(**(data.get("settings") or {}))
    return targets, float(data.get("monthly_budget_usd", 0)), settings


def load_holdings(path: Path) -> dict:
    if not path.is_file():
        raise FileNotFoundError(f"{path} not found. Run: python -m us_invest init")
    data = json.loads(path.read_text())
    data.setdefault("cash_usd", 0.0)
    data.setdefault("positions", {})
    data.setdefault("trades", [])
    return data


def save_holdings(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    with os.fdopen(fd, "w") as stream:
        json.dump(data, stream, indent=2, sort_keys=True)
    os.replace(tmp, path)


def record_buy(
    data: dict, symbol: str, amount_usd: float, price: float, fee_usd: float, when: str | None = None
) -> None:
    """Update holdings after you placed a buy on Groww."""
    symbol = symbol.upper()
    if amount_usd <= 0 or price <= 0 or fee_usd < 0:
        raise ValueError("amount and price must be positive, fee cannot be negative.")
    total = amount_usd + fee_usd
    if total > data["cash_usd"] + 0.005:
        raise ValueError(
            f"Not enough cash: need ${total:,.2f}, have ${data['cash_usd']:,.2f}. "
            "Use `deposit` first if you added money."
        )
    shares = amount_usd / price
    data["cash_usd"] = round(data["cash_usd"] - total, 2)
    data["positions"][symbol] = data["positions"].get(symbol, 0.0) + shares
    data["trades"].append(
        {
            "date": when or date.today().isoformat(),
            "type": "BUY",
            "symbol": symbol,
            "amount_usd": amount_usd,
            "price": price,
            "fee_usd": fee_usd,
            "shares": shares,
        }
    )


def record_deposit(data: dict, amount_usd: float, when: str | None = None) -> None:
    if amount_usd <= 0:
        raise ValueError("Deposit must be positive.")
    data["cash_usd"] = round(data["cash_usd"] + amount_usd, 2)
    data["trades"].append(
        {"date": when or date.today().isoformat(), "type": "DEPOSIT", "amount_usd": amount_usd}
    )


def settings_dict(settings: Settings) -> dict:
    return asdict(settings)

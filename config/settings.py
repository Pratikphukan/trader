"""Central configuration. Edit values here, not in code.

All risk limits are enforced by trader/risk/manager.py before orders reach the
broker layer. Lowering these is safe; raising them deserves a code review on
yourself.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


@dataclass(frozen=True)
class RiskLimits:
    """Hard limits the engine refuses to violate.

    Sized for ~₹50,000 of starting capital. Adjust together if you change
    capital — they're not independent.
    """

    max_capital_per_position_inr: float = 5_000.0
    max_concurrent_positions: int = 10
    max_daily_loss_inr: float = 1_000.0
    max_daily_orders: int = 20
    min_cash_buffer_inr: float = 2_000.0
    # Only LIMIT orders are allowed. Market orders can fill at terrible prices
    # on illiquid stocks or during gaps.
    allowed_order_types: tuple[str, ...] = ("LIMIT",)


@dataclass(frozen=True)
class RegimeConfig:
    """Market-regime filter settings.

    When enabled, strategies only trade in regimes they've declared as
    compatible. The default index proxy is NIFTYBEES (Nifty 50 ETF) because
    it trades as a regular stock on NSE and works with our historical API.
    """

    enabled: bool = True
    index_symbol: str = "NIFTYBEES"
    fast_window: int = 20
    slow_window: int = 50
    slope_lookback: int = 10


@dataclass(frozen=True)
class StrategyParams:
    sma_fast: int = 20
    sma_slow: int = 50
    rsi_period: int = 14
    rsi_oversold: float = 30.0
    rsi_overbought: float = 70.0
    # How far inside the spread to place limit orders, as a fraction of LTP.
    # 0.001 = 0.1% — usually fills within seconds on liquid Nifty 50 names.
    limit_offset_pct: float = 0.001


@dataclass(frozen=True)
class Settings:
    trading_mode: str = field(default_factory=lambda: os.getenv("TRADING_MODE", "paper"))
    log_level: str = field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))

    # Starting capital for paper trading / backtests. Live mode ignores this
    # (the real Groww account balance is the source of truth). Keep the risk
    # limits above in proportion if you change this.
    starting_cash: float = 50_000.0

    # Liquid large-caps — safer for a learning bot than mid/small caps.
    watchlist: tuple[str, ...] = (
        "ADANIPOWER",
        "ADANIENSOL",
        "ADANIGREEN",
        "SOLARINDS",
        "ADANIENT",
        "ENRIN",
        "CGPOWER",
        "HINDALCO",
        "CUMMINSIND",
        "ZYDUSLIFE",
        "ABB",
        "ADANIPORTS",
        "SIEMENS",
        "VBL",
        "COALINDIA",
        "ASIANPAINT",
        "TATAPOWER",
        "NESTLEIND",
        "MOTHERSON",
        "DIVISLAB",
        "GRASIM",
        "APOLLOHOSP",
        "SUNPHARMA",
        "HINDZINC",
        "DMART",
        "JSWSTEEL",
        "BOSCHLTD",
        "MAZDOCK",
        "NTPC",
        "CIPLA"
    )

    # Candle interval for both backtest and live signals.
    candle_interval: str = "1d"  # daily — start simple, move to "15m" later.

    risk: RiskLimits = field(default_factory=RiskLimits)
    strategy: StrategyParams = field(default_factory=StrategyParams)
    regime: RegimeConfig = field(default_factory=RegimeConfig)

    logs_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "logs")

    def is_live(self) -> bool:
        return self.trading_mode.lower() == "live"


SETTINGS = Settings()

# trader

An automated trading bot for Indian equities (NSE/BSE) via the **Groww Trading API**.

> **Status**: scaffolding. The bot runs end-to-end in **paper mode** out of the box. Switching to live mode requires a Groww API subscription and an explicit env-var flip.

## Philosophy — read this first

Trading bots lose real money in real ways. This project is structured around three guardrails:

1. **3-phase workflow**: backtest → paper trade → small live capital. Don't skip steps.
2. **Hard risk limits in code**: max position size, max concurrent positions, daily loss cap. The engine refuses to place orders that violate them.
3. **Broker abstraction**: identical strategy code runs against the `PaperBroker` (simulated) or the `GrowwBroker` (real). Toggle with one env var.

## Project layout

```
trader/
├── config/settings.py        # Watchlist, risk limits, strategy params
├── trader/
│   ├── broker/               # PaperBroker, GrowwBroker (same interface)
│   ├── data/                 # Live WebSocket feed + historical loader
│   ├── strategies/           # SMA crossover, RSI mean reversion
│   ├── risk/                 # Position sizing + daily loss kill-switch
│   ├── engine.py             # Main live/paper event loop
│   └── backtest.py           # Historical backtest runner
├── notebooks/                # Jupyter exploration
└── logs/                     # Every signal, order, fill — append-only
```

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env and add your Groww API credentials (only needed for live mode)
```

## Usage

### 1. Backtest a strategy on history

```bash
python -m trader.backtest --strategy sma --symbols RELIANCE,TCS,INFY --days 90
python -m trader.backtest --strategy rsi --symbols RELIANCE,TCS,INFY --days 90
```

Outputs a summary (total P&L, win rate, max drawdown, Sharpe-ish ratio) and writes trades to `logs/backtest_<strategy>_<timestamp>.csv`.

### 2. Paper trade against live market data

```bash
# .env should have TRADING_MODE=paper
python -m trader.engine --strategy sma
```

Uses real Groww live data, simulated fills. Persists state to `logs/paper_state.json` so it survives restarts.

### 3. Go live (only after weeks of successful paper trading)

```bash
# Edit .env: TRADING_MODE=live
python -m trader.engine --strategy sma --confirm-live
```

The `--confirm-live` flag is a deliberate friction step. Without it, the engine refuses to place real orders.

## Default risk limits (configured for ~₹25,000 capital)

| Limit | Value | Why |
|---|---|---|
| Max capital per position | ₹2,500 | ~10% of capital |
| Max concurrent positions | 3 | Diversification floor |
| Max daily loss | ₹500 | ~2% kill-switch |
| Max daily orders | 20 | Catches runaway loops |
| Allowed order types | LIMIT only | No accidental market orders |

Edit `config/settings.py` to change these. They are enforced by `trader/risk/manager.py` before every order — the broker layer never sees a non-compliant order.

## Important warnings

- **This is not financial advice.** Strategies in `trader/strategies/` are educational starting points, not money-makers.
- **Backtest results overstate live performance.** Slippage, brokerage (~₹20/order on Groww), STT, and the fact that real markets react to *you* are not modeled. Discount backtest returns by at least 30–50%.
- **SEBI rules on algo trading are evolving.** For personal accounts and small capital this is currently fine, but read SEBI's latest algo-trading circular before you scale up.
- **Groww API quirks**:
  - Historical retention depends on the candle interval: intraday (1m–4h) is capped at 3 months, daily goes back ~3 years, weekly is unlimited.
  - Historical API is rate-limited (10 req/sec, 300/min, shared with all Live Data calls). `GrowwHistoricalProvider` throttles to 6/sec and retries with exponential backoff on rate-limit errors.
  - The WebSocket feed reconnect logic in `LiveFeed` is bare-bones; harden it before relying on it for production runs.

## License

Private. Do not share API keys or .env file.

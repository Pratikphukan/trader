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

### Track the US market (read-only)

The US tracker is separate from the Groww/NSE broker and engine. It never reads
Groww credentials and has no order-placement path. It uses Massive's broad US
equities reference catalog and grouped end-of-day bars. **Massive's universe is
not verified to match every security available on Groww**, so the Sheet marks
Groww membership as unknown instead of claiming exact Groww coverage. Groww's
[documented trading API](https://groww.in/trade-api/docs) describes market data
and trading for Indian exchanges; it does not provide the US catalog needed to
certify exact Groww membership. Massive documents its [US ticker
reference](https://massive.com/docs/rest/stocks/tickers/all-tickers) and
[grouped daily bars](https://massive.com/docs/rest/stocks/aggregates/daily-market-summary).

```bash
# Put MASSIVE_API_KEY=... in .env (or export it in your shell)
python -m trader.us_tracker refresh
python -m trader.us_tracker search apple --sort-by close --descending
python -m trader.us_tracker export --csv data/us_tracker/latest.csv
```

The refresh stores catalog metadata and daily snapshots in
`data/us_tracker/tracker.sqlite3`. A snapshot includes explicit unavailable rows
when a symbol has no bar. `refresh --sheets` also replaces the private `US Stock
Tracker` worksheet. CSV export supports `--query`, `--sort-by`, and
`--descending`.

#### Google Sheets and GitHub Actions setup

The scheduled workflow follows MFHelper's OAuth + `gspread` pattern. Create a
private Google Sheet, then authorize the Google account that owns or can edit it:

1. Put a Google OAuth **Desktop app** client JSON at `config/credentials.json`.
2. Run `python -m trader.us_tracker authorize-sheets` once and complete Google's
   consent screen. This writes `data/us_tracker/token.json` locally.
   For a local Sheets publish, also set `US_STOCKS_SPREADSHEET_ID` in `.env`.
3. In the `trader` GitHub repository, add these Actions secrets:
   `MASSIVE_API_KEY`, `GCP_CREDENTIALS_JSON`, `GCP_TOKEN_JSON`, and
   `US_STOCKS_SPREADSHEET_ID`. Encode the two OAuth JSON files as Base64, as in
   MFHelper's setup. `US_STOCKS_WORKSHEET` is an optional repository variable;
   it defaults to `US Stock Tracker`.
4. Run **Actions → US stocks daily snapshot → Run workflow** once. The workflow
   updates the Sheet and caches the SQLite database. It never publishes a
   website or commits market data to Git.

The schedule refreshes the catalog and prices daily at 05:30 UTC Tuesday–Saturday, after midnight in New York in both
standard and daylight time, so the previous US session's EOD bar is available.
Massive's free Stocks Basic plan is documented with end-of-day data and a
5-request/minute limit; initial catalog pagination can take a few minutes.
Check [Massive's plan details](https://massive.com/pricing) before relying on
the provider, since access and terms can change.

The workflow keeps the latest full snapshot in Sheets. SQLite retains a rolling
180 calendar days and is stored in GitHub Actions cache to avoid public commits;
cache retention is managed by GitHub and should not be treated as permanent
archival storage.

#### Build a US watchlist

`scripts/build_us_watchlist.py` mirrors the Indian watchlist screen: it applies an
average daily dollar-volume floor, then ranks the survivors by trailing price
momentum. It also reports annualized historical volatility. It does not predict
returns or place orders.

The exact Groww US catalog still has no documented public export in this
project. For a Groww-filtered screen, provide a CSV at
`data/us_tracker/groww_us_symbols.csv` with a `symbol` column. The CSV should
come from a Groww-verified list. If you do not have one, opt into the broad
Massive universe explicitly; the output will say Groww membership is unverified.

```bash
# Broad US market screen; Groww membership is not verified
python -m scripts.build_us_watchlist --allow-unverified --backfill-history

# Or filter against a Groww-verified CSV
python -m scripts.build_us_watchlist \
  --groww-symbols data/us_tracker/groww_us_symbols.csv \
  --backfill-history --top 20
```

The one-time history backfill fetches grouped bars by session date. On Massive's
free plan it can take around 20 minutes for a 90-bar screen because requests are
throttled. Later screens reuse the stored 180-day SQLite history. The full ranked
results are saved to `logs/us_watchlist_screen.csv`; the top symbols are printed
as a paste-ready tuple for review.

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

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

## Default risk limits

| Limit | Value |
|---|---:|
| Max capital per position | ₹5,000 |
| Max concurrent positions | 10 |
| Max daily loss | ₹1,000 |
| Max daily orders | 20 |
| Allowed order types | LIMIT only |

These values come from `config/settings.py`. The risk manager enforces them before it sends an order.

## Check your Groww portfolio against bot state

The Groww MCP OAuth connection currently fails with an issuer metadata mismatch
(expected `https://api.groww.in/`, received `https://groww.in`). Until Groww
fixes that, you cannot fetch a snapshot through this connection.

When the MCP is available, use a prompt such as:

> Read my equity holdings using Groww read tools only. Return a JSON array with
> each holding's symbol, quantity, and average price (or invested value). Do
> not place or change any orders.

Save only that array to `logs/groww_holdings_snapshot.json`; the file is
ignored by Git because it contains private account data. Do not copy
credentials or access tokens into the snapshot.

Then compare it with the bot's saved state:

```bash
python -m scripts.reconcile_holdings \
  --snapshot logs/groww_holdings_snapshot.json \
  --state logs/state_paper_<strategy>.json
```

Omit `--state` to report only on the Groww snapshot. The comparison is
informational: paper holdings normally differ from real account holdings, and
the position-size/count checks apply the bot's limits to the whole Groww
account. Those account-level warnings do not establish that a bot order broke a
limit.

The repository's Cursor rule and `AGENTS.md` tell the agent not to use Groww
MCP order tools. They are best-effort instructions, not technical controls:
the hosted MCP may still expose order tools. A hard read-only boundary needs a
read-only tool allowlist or proxy. Never send orders through MCP based on this
report.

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

## Monthly US investing helper (`us_invest/`)

A small, read-only tool that tells you what to buy each month to move toward a target mix.
It never places orders and never contacts Groww (Groww has no US-stocks API).

```bash
python -m us_invest init                         # create data/us_invest/portfolio.yaml and holdings.json
python -m us_invest plan --budget 150            # what to buy this month
python -m us_invest deposit 100                  # you added dollars on Groww
python -m us_invest record SPY 34.21 --price 728.08 --fee 1   # you bought on Groww
python -m us_invest status                       # current mix vs target
```

Your files in `data/us_invest/` are git-ignored. Prices come from `yfinance`.

### Daily report and email

```bash
python -m us_invest check
python -m us_invest email --dry-run
```

The report shows portfolio weights, daily and weekly changes, the 200-day
average, 52-week drawdown, available business metrics, VIX, attention flags,
and the **unchanged output of the monthly plan**. A weekly-jump flag repeats
the plan's existing “Wait” rule. The report never changes holdings or places
orders. Yahoo Finance is an unofficial source; missing or stale data is shown
as unavailable.

For local email, create a Gmail app password and set these environment
variables in your shell (never commit them):

```bash
export GMAIL_ADDRESS="you@gmail.com"
export GMAIL_APP_PASSWORD="your-app-password"
export EMAIL_TO="you@example.com"
python -m us_invest email
```

The dry run fetches and renders the report but sends no email.

#### Google Sheet setup for the scheduled report

The scheduled workflow reads your portfolio from one Google spreadsheet and
stores report history there. It does not use Groww MCP or place trades.

1. In Google Cloud Console, create or choose a project and enable the Google
   Sheets API.
2. Create a service account and a JSON key. Keep the key private. Share your
   spreadsheet with the service account's `client_email` as an Editor. Share it
   only with accounts that should see your holdings.
3. Set the spreadsheet ID in your local shell and point to the downloaded key:

   ```bash
   export GOOGLE_SHEET_ID="the-id-between-/d/-and-/edit-in-the-sheet-url"
   export GOOGLE_SERVICE_ACCOUNT_FILE="$HOME/Downloads/service-account.json"
   python -m us_invest sheet init
   ```

   The command creates these six tabs and seeds the first three from your local
   `data/us_invest/` files. It stops if a tab already has data. `--force` replaces
   the contents of all six tabs, so use it only when you intend to reseed them.

   | Tab | Columns | What it stores |
   |---|---|---|
   | `Targets` | `symbol`, `weight_pct` | Target percentages, including `CASH`; they must total 100. |
   | `Holdings` | `symbol`, `shares` | Current share quantities. |
   | `Settings` | `key`, `value` | `cash_usd`, `monthly_budget_usd`, `holdings_updated_on`, and optional plan settings. |
   | `PE_History` | `date`, `symbol`, `forward_pe` | Daily forward P/E history. |
   | `Flags_Last` | `key`, `text`, `run_date` | The previous successful report's active flags. |
   | `Run_Log` | `run_date`, `flag_count`, `data_quality`, `sent` | A short log of successful sends. |

   When editing holdings, update `holdings_updated_on` to the date you made the
   change. Blank share or target cells are errors; enter `0` explicitly when
   that is the intended value. Use plain numbers without `$` or commas.

4. Add these repository **Settings → Secrets and variables → Actions** secrets:

| Secret | Value |
|---|---|
| `GMAIL_ADDRESS` | Gmail sender address |
| `GMAIL_APP_PASSWORD` | Gmail app password |
| `EMAIL_TO` | Recipient address |
| `GOOGLE_SHEET_ID` | ID from the spreadsheet URL |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | Entire service-account JSON key file contents |

The workflow reads and updates the spreadsheet and never prints credentials,
holdings, or report contents to its logs. If the sheet cannot be read, the run
fails; it does not fall back to old local or secret data. After adding the new
secrets, run **Actions → US daily portfolio report → Run workflow** and confirm
the email and history tabs are correct. Then delete the old
`US_INVEST_PORTFOLIO_YAML` and `US_INVEST_HOLDINGS_JSON` secrets.

The job runs weekdays at 21:30 UTC (03:00 IST the following morning). The
local `record` and `deposit` commands still update `data/us_invest/holdings.json`
only. When the sheet is configured, it is the source used for the report, so
reflect those trades in the `Holdings` tab and update `holdings_updated_on`.
`GOOGLE_SERVICE_ACCOUNT_FILE` is for local runs; do not commit the key file.
Rotate it by creating a new key, updating the GitHub secret, and revoking the
old key in Google Cloud.

### US watchlist: which stocks are worth a look?

`python -m us_invest watchlist` ranks a US stock universe the same way
`scripts/build_watchlist.py` does for India: drop stocks that trade too thinly,
then rank the rest by recent momentum.

```bash
python -m us_invest watchlist --dry-run          # print only, write nothing
python -m us_invest watchlist                    # also save a CSV (and the sheet tab)
python -m us_invest watchlist --universe nasdaq100 --top 20 --min-traded-value-musd 200
```

- **Universe:** S&P 500 (default) or Nasdaq-100, fetched from a public page. If that fails, a
  built-in list of 50 large stocks is used and the output says so.
- **Liquidity floor:** average daily traded value (price x volume) of at least $100M by default.
- **Rank:** by return over the lookback (90 days by default). The table also shows 6-month
  return, volatility, and distance from the 200-day average.
- **Notes:** "price above budget" marks a share price above your monthly budget;
  "below liquidity floor" marks stocks left out of the ranking (they stay in the CSV).
- **Output:** the table, `data/us_invest/watchlist.csv`, and, when `GOOGLE_SHEET_ID` is set, a
  `Watchlist` tab that is replaced on every run. Nothing else in the sheet is touched.

It never changes `Targets` or `Holdings` and never trades. Momentum looks backward, and the
universe is today's list, so treat the result as a list to research, not a recommendation.

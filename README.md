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
python -m us_invest email --dry-run --html-out /tmp/us-report.html
```

The report shows portfolio weights, daily and weekly changes, 50-day and
200-day average values and distance from each, 52-week drawdown, analyst target price and
implied upside, recent EPS surprises, VIX level and daily change, and the US
10-year yield. It also includes available business metrics, attention flags,
and the **unchanged output of the monthly plan**. A weekly-jump flag repeats
the plan's existing “Wait” rule. The report never changes holdings or places
orders. Yahoo Finance is an unofficial source; missing or stale data is shown
as unavailable. Indicator history is kept in a private Supabase Postgres table. Set
`SUPABASE_DB_URL` to the Supabase **Session pooler** connection string to enable it. The
GitHub Actions workflow runs `python -m us_invest history sync` in its own job before the
email job. That writer job backfills up to 60 trading days for new symbols and replaces the
whole row when a symbol/date is synced again, including replacing old snapshot values with
NULL when the new run has no value. The email job only reads history and still runs if sync
fails or is skipped. To sync locally, export `SUPABASE_DB_URL` and run:

```bash
python -m us_invest history sync
```

The table is named `indicator_history`; query it from Supabase SQL Editor or your SQL client.
It is protected by Row Level Security, and this tool accesses it with the server-side database
URL. Keep that URL in GitHub Actions secrets and out of source control.

For local email, create a Gmail app password and set these environment
variables in your shell (never commit them):

```bash
export GMAIL_ADDRESS="you@gmail.com"
export GMAIL_APP_PASSWORD="your-app-password"
export EMAIL_TO="you@example.com"
python -m us_invest email
```

The dry run fetches and renders the report but sends no email. Use `--html-out`
to save the styled HTML version locally for preview; it requires `--dry-run`
and does not write to the Google Sheet.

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

The workflow starts weekdays at 21:15 UTC (02:45 IST the following morning). It syncs
indicator history first, then waits until 03:00 IST before sending the report. If GitHub starts
the workflow late, email follows the sync as soon as the jobs allow. The
local `record` and `deposit` commands still update `data/us_invest/holdings.json`
only. When the sheet is configured, it is the source used for the report, so
reflect those trades in the `Holdings` tab and update `holdings_updated_on`.
`GOOGLE_SERVICE_ACCOUNT_FILE` is for local runs; do not commit the key file.
Rotate it by creating a new key, updating the GitHub secret, and revoking the
old key in Google Cloud.

### Browse indicator history locally

Install the dashboard dependencies, make sure `SUPABASE_DB_URL` is set to the Supabase
Session pooler URL, then start the read-only dashboard:

```bash
python -m pip install -r requirements-dashboard.txt
streamlit run us_invest/dashboard.py
```

Open the local URL printed by Streamlit (usually `http://localhost:8501`). Choose a symbol
from the database and click a table column header to sort its saved indicator history.
Running locally is the safer option because the database credential stays on your machine.

### Deploy privately to Streamlit Community Cloud

Deploy `us_invest/dashboard.py` from this private GitHub repository and keep the app private.
Community Cloud detects a standard `requirements.txt` beside the app entrypoint, so
`us_invest/requirements.txt` includes the root `requirements-dashboard.txt`. The daily
workflows continue installing only the smaller root `requirements.txt`.

Add this in the app's server-side Secrets settings:

```toml
SUPABASE_DB_URL = "your Supabase Session pooler URL"
```

This URL connects as Supabase's `postgres` owner role. The app code only reads, but the
credential itself has owner-level database privileges. Keep the hosted app private. A
dedicated read-only database role for the dashboard would reduce the impact of a leaked
credential and is a future improvement. Do not commit `.streamlit/secrets.toml`; it is
ignored by Git.

## US financial health

See [US financial health](us_invest/FINANCIAL_HEALTH.md) for manual S&P 500
batches, required secrets, and the Streamlit view. The collector has no schedule.

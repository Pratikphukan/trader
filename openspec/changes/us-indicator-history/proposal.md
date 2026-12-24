# Proposal

## Why

The daily report shows today's numbers only. It cannot say "RSI was 55 ten days ago and is 78
now", because nothing keeps a record. A few values (forward P/E, analyst target) cannot be
rebuilt later, since Yahoo only shows today's value. Price-based indicators (RSI, moving
averages, beta) can be rebuilt, but the report does not compute most of them yet. Google Sheets
works for hand-edited inputs, but it is a poor place for a log that grows every day.

## What Changes

- **New indicators** computed from the daily prices we already download: RSI (14), MACD
  (12, 26, 9), volume ratio (vs 20-day average), beta vs SPY, 60-day max drawdown, and 20-day
  volatility. SMA 50, SMA 200 and drop from the 52-week high are reused.
- **New store:** a Postgres database on Supabase (free plan) holds an `indicator_history` table,
  one row per date and symbol. The daily job connects with the `SUPABASE_DB_URL` secret.
- **Separate history job:** a dedicated job syncs indicator history before the email job. It
  inserts new date/symbol rows and replaces price-based values on a same-day rerun. Missing
  forward P/E or target-price values preserve the last known snapshot, so there are never duplicate
  date/symbol rows. The email job only reads history.
- **60-day backfill:** the first run fills the last 60 days of price-based columns from the
  price history. Snapshot columns (forward P/E, analyst target) start empty and fill from the
  day this ships.
- **Email:** one short trend line per stock, and flags only for clear events (price crosses
  below the 200-day average, RSI above 70 or below 30, volume above 2x average).
- **Safe failure:** if the database is down or the secret is missing, the report still sends
  and says history could not be saved. The email never depends on the database. The local
  `email --dry-run` command reads history but does not update the database or Sheets; the separate
  history job owns all inserts and updates.
- **Unchanged:** `Targets`, `Holdings`, `Settings`, `PE_History`, `Flags_Last` and `Run_Log`
  stay in Google Sheets. Moving them is a separate, later decision.

## Capabilities

### New Capabilities
- `us-indicator-history`: computes the indicators, stores one row per date and symbol in
  Postgres with a 60-day backfill, and shows the trend and clear-event flags in the report.

### Modified Capabilities

None. There are no main specs yet under `openspec/specs/`, so the report changes are described
inside the new capability.

## Impact

- New `us_invest/indicators.py` (pure math) and `us_invest/store.py` (Postgres read and write).
- `us_invest/metrics.py`: keep the price history frame long enough for the new indicators.
- `us_invest/report.py`, `us_invest/email_html.py`: trend lines and flags.
- `us_invest/cli.py`: add a `history sync` writer command; keep the `email` command read-only with
  respect to indicator history.
- `requirements.txt`: add `psycopg[binary]`.
- `.github/workflows/us-daily-report.yml`: run a history-sync job before a separate email job;
  the email job must still run if history sync fails. Pass `SUPABASE_DB_URL` as an environment variable.
- New secret `SUPABASE_DB_URL` (already saved in GitHub). No database password is stored in the
  repository or in the logs.

# Design

## Approach

Three small pieces, each easy to test alone:

1. `us_invest/indicators.py`: pure functions. They take a price table and return numbers. No
   network and no database.
2. `us_invest/store.py`: the only module that talks to Postgres. It exposes a few functions the
   rest of the code uses, so the storage can change later.
3. Wiring in `cli.py`, `report.py` and `email_html.py`.

Use two separate GitHub Actions jobs. The `indicator-history` job runs
`python -m us_invest history sync`: it reads prior history, computes current and backfill rows, and
upserts them before the `email-report` job starts. The email job reads the resulting history,
builds and sends the report, and never writes indicator history. Give it an `always()`-style
condition so a failed or skipped history job does not suppress the email. Start the workflow at
02:45 IST, then wait in the email job until 03:00 IST on scheduled runs. Pass the history job's
result to the email job so it can say history could not be saved when sync failed. A missing
database URL is reported as not configured. If the history read itself fails, the trend line says
"history building".

The local `email --dry-run` command reads history and renders the report but performs no database
or Google Sheets writes. The explicit `history sync` command owns inserts and same-day updates.

## Prices

`fetch_price_metrics` already downloads one year of daily prices per symbol and keeps only a few
numbers. It will also keep a plain table of date, close and volume per symbol, so indicators are
computed from the same download. No extra network calls. SPY is already in the tracked list, so
beta reuses its prices. If SPY is missing, beta is empty.

## Indicators (`indicators.py`)

| Indicator | Formula | Needs |
|---|---|---|
| RSI 14 | Wilder smoothing of gains and losses over 14 days. `100 - 100 / (1 + avg_gain / avg_loss)`. Empty for a flat window; 100 with gains and no losses; 0 with losses and no gains. | 15+ closes |
| MACD | `EMA12 - EMA26`, signal = `EMA9` of MACD | 35+ closes |
| Volume ratio | latest volume / mean of previous 20 volumes | 21+ rows with volume |
| Beta | covariance of daily returns with SPY / variance of SPY returns, 1 year | 60+ shared days |
| Max drawdown 60d | worst `close / running max - 1` in the last 60 closes | 60 closes |
| Volatility 20d | standard deviation of 20 daily returns, annualized by `sqrt(252)` and shown as a percentage | 21+ closes |

SMA 50, SMA 200 and drop from the 52-week high are computed per day from the same table. This is
what makes the 60-day backfill possible: for each of the last 60 days the indicators use only
data up to that day (no look-ahead).

All functions return `None` when the data is too short. They never raise on short or flat data.

## Table

```sql
create table if not exists indicator_history (
  date          date    not null,
  symbol        text    not null,
  close         numeric,
  sma50         numeric,
  sma200        numeric,
  rsi14         numeric,
  macd          numeric,
  macd_signal   numeric,
  volume_ratio  numeric,
  beta          numeric,
  drawdown_60d  numeric,
  volatility_20d numeric,
  fwd_pe        numeric,
  target_price  numeric,
  updated_at    timestamptz not null default now(),
  primary key (date, symbol)
);
alter table indicator_history enable row level security;
```

- Writes use `insert ... on conflict (date, symbol) do update`, so a rerun replaces price-based
  values with the later run's values.
- Forward P/E and target price use `coalesce` on update: a fresh value replaces the old value,
  while a missing value keeps the last known snapshot instead of erasing it.
- The job connects as the table owner (the `postgres` role through the pooler), which is not
  subject to Row Level Security. RLS stays on so the table is closed to the public API.

## Connection

- Driver: `psycopg` (v3, with the binary wheel).
- URL from `SUPABASE_DB_URL`, the **Session pooler** string (IPv4, port 5432). Plain direct
  strings use IPv6 and often fail from GitHub runners.
- `sslmode=require` is added if missing. Connect timeout 10 seconds.
- Auto-prepare is turned off (`prepare_threshold=None`), so the code also works through a
  transaction pooler if the URL ever changes.
- A password with `@` or other special characters must be percent-encoded in the URL. The code
  does not try to repair it. It reports "could not parse the database URL" without printing it.
- Errors are logged by type and a short message only. The URL, host and password are never
  printed.

## Backfill

- Per symbol, ask the table for the earliest and latest stored date.
- If the symbol has no rows, compute indicators for each of the last 60 trading days from the
  year of prices and write them in one batch from the history-sync job.
- Otherwise write only the latest price date.
- Snapshot columns are written only for the latest date.
- The email job never inserts or updates rows; it reads whatever the history-sync job completed.

## Trend line and flags

- Read the last 12 trading days per symbol in one query.
- Keep each trend line compact for email. Use short labels for RSI and its 10-day comparison,
  200-day relation, MACD/signal, volume ratio, beta, 60-day drawdown, and annualized 20-day volatility.
- Cross flag: previous close vs previous SMA 200, and latest close vs latest SMA 200 (needs two
  stored rows or the table computed in memory, which we have).
- Flags go through `Flag` and `diff_flags` like today's flags, so "New" and "Cleared" work.
- The stale-prices flag is not part of this change.

## Risks and decisions

| Risk | Decision |
|---|---|
| Database down at run time | History sync reports failure; the dependent email job still runs and adds one status line. |
| Supabase free project pauses after inactivity | A daily run counts as activity. If it still pauses, the next run reports the failure in the email. |
| Duplicate rows | Primary key plus upsert. |
| Secret leaks in logs | No URL printing. Tests check error text for the URL and password. |
| Yahoo data gaps and splits | Use unadjusted close like today. A split can create a false drawdown. Noted, not fixed here. |
| Tests touching a real database | Unit tests use a fake connection. One optional integration test runs only when `SUPABASE_DB_URL` is set, against a temporary table name. |
| Two runs at the same time | The upsert is safe. The workflow also gets a concurrency group. |

## Assumptions (change the proposal if any is wrong)

- Only `indicator_history` goes to Postgres. The other tabs stay in Google Sheets.
- Rolling window: keep only the latest 60 rows (trading days) per symbol. After each successful write, delete older rows. Old data is not stored.
- Pruning runs only after a successful upsert, so a failed write never deletes anything. Symbols removed from Targets keep their last 60 rows.
- The row date is the latest price date, not the date the job ran.
- RSI, SMA and volume come from unadjusted daily closes.
- Free Supabase limits are enough: about 8 symbols per day is a few thousand rows a year.
- ETFs (SPY, QQQ) get the same indicators as stocks.

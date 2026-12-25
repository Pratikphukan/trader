# US Invest: Indicator History

Status: implemented. The current requirements and acceptance scenarios are in
`openspec/changes/us-indicator-history/`; this file summarizes the shipped behavior.

## Purpose

Keep a rolling daily history of price and business indicators for tracked US symbols.
The email uses recent rows for concise trend context and flags.

Indicators describe past and current data. They are not buy or sell signals.

## Data and calculations

Price-based indicators include SMA 50, SMA 200, RSI 14, MACD, volume ratio, beta
against SPY, 60-day drawdown, and 20-day volatility. Snapshot business data includes
forward P/E and analyst target price.

Price history currently comes from a one-year Yahoo Finance fetch. A backfill creates
rows for up to the latest 60 trading dates for a symbol. Each date is calculated using
only observations through that date. If a date has fewer than 200 available closes,
its SMA 200 stays empty; the fetch window is intentionally unchanged for now. New
symbols can also have empty indicators until enough price history exists.

Business snapshots cannot be reconstructed for earlier dates. They are stored from the
current fetch on the latest row only. On a same-date upsert, a missing new forward P/E
or target price preserves the value already stored for that row.

## Storage and sync

- Store history in the Supabase Postgres table `public.indicator_history`.
- Use one row per date and symbol, keyed by `(date, symbol)`.
- Keep the latest 60 rows per symbol. Pruning happens after a successful upsert.
- The GitHub Actions workflow runs the indicator-history job before the email job.
  The email job reads history and does not write to Postgres.

## Email behavior

The report uses recent history for short per-symbol trend lines and clear-event flags.
Missing values are shown as unavailable; they are not replaced with invented numbers.
ETFs do not have earnings dates or analyst targets.

## Code references

- Calculations and backfill: `us_invest/indicators.py`
- Database operations and retention: `us_invest/store.py`
- Sync and report commands: `us_invest/cli.py`
- Workflow: `.github/workflows/us-daily-report.yml`

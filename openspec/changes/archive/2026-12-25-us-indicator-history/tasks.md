# Tasks

## 1. Indicator math (no network, no database)

- [x] 1.1 Add `us_invest/indicators.py` with `rsi`, `macd`, `volume_ratio`, `beta`, `max_drawdown`, `volatility`; verify tests against small hand-checked series for each, and that each returns `None` on short data
- [x] 1.2 Add a flat-price test (all closes equal) and a zero-volume test; verify RSI and volume ratio return `None`, not an error
- [x] 1.3 Add `indicators_for_history(frame, spy_frame, as_of)` that returns one row of values using only data up to `as_of`; verify a test that changing a later price does not change an earlier row (no look-ahead)

## 2. Keep prices for the calculation

- [x] 2.1 Make `fetch_price_metrics` also return the date, close and volume table per symbol, without extra network calls; verify with a fake ticker that the table is returned and `PriceMetrics` is unchanged
- [x] 2.2 Add the 60-day row builder `backfill_rows(frame, spy_frame)`; verify a test with 120 days returns 60 rows, and a 30-day frame returns rows with `sma200` empty

## 3. Storage

- [x] 3.1 Add `psycopg[binary]` to `requirements.txt`
- [x] 3.2 Add `us_invest/store.py` with `connect(url)`, `ensure_table(conn)`, `read_recent(conn, symbols, days)`, `symbols_without_rows(conn, symbols)`, `upsert_rows(conn, rows)`; use `on conflict (date, symbol) do update` to replace price-based values and preserve existing P/E/target snapshots when the new values are NULL; verify tests with a fake connection that check the SQL, the parameters, and that a rerun replaces a row
- [x] 3.3 Verify an error test: a bad URL and a failing connection raise a clear `StoreError` whose text contains neither the URL nor the password
- [x] 3.4 Create the table and enable Row Level Security through `ensure_table`; verify the SQL contains `enable row level security`

## 4. Wiring

- [x] 4.1 Add `python -m us_invest history sync` as the database writer; keep `email` read-only for indicator history. Verify sync reads/backfills/upserts, and the email flow continues after a failed or skipped sync
- [x] 4.2 When `SUPABASE_DB_URL` is unset, skip the history job without an error; verify the email job still runs
- [x] 4.3 Add the one-line "history could not be saved" note to the report; verify it shows no connection details
- [x] 4.4 Add separate history-sync and email jobs to `.github/workflows/us-daily-report.yml`; schedule workflow at 02:45 IST, wait until 03:00 IST before scheduled email, keep email running if sync fails, pass the sync result, and verify workflow YAML

## 5. Report

- [x] 5.1 Add the trend line per stock in the text report and the HTML email; verify tests for the normal line, "history building", and "not enough history"
- [x] 5.2 Add the three clear-event flags (cross below the 200-day average, RSI above 70 or below 30, volume ratio above 2); verify one test per flag and one test where no flag fires
- [x] 5.3 Verify the new flags work with `diff_flags` (new, continuing, cleared)

## 5b. Keep only 60 days per stock

- [x] 5b.1 Add `prune_old_rows(conn, keep=60)` in `store.py`; verify the delete SQL ranks rows per symbol by date, passes `keep`, commits, rejects `keep < 1`, and raises a safe `StoreError`
- [x] 5b.2 Call it in `history sync` only after a successful upsert; verify it runs after the write and never when the write fails

## 6. Check on real data

- [ ] 6.1 Run `python -m us_invest history sync` with `SUPABASE_DB_URL` set locally; verify rows appear in Supabase and a second run replaces price-based values per symbol/date while preserving stored P/E/target values when the new snapshot values are missing. Confirm `email --dry-run` does not write to the database
- [ ] 6.2 Verify a short-history symbol (ANT) has empty `sma200` and the report says "not enough history"
- [ ] 6.3 Run the GitHub workflow by hand (`workflow_dispatch`); verify the email arrives and the table has the new rows
- [x] 6.4 Add a short README section: the secret name, how to read the table, that the Session pooler string is required, and that history sync runs separately from email

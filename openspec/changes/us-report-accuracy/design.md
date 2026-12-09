## Context

What exists on `main`:

- `storage.py`: `load_config` (portfolio.yaml) and `load_holdings` (holdings.json); folder from
  `US_INVEST_DIR`.
- `metrics.py`: `PriceMetrics`, `BusinessMetrics`, fetchers, and a 7-day business cache.
- `report.py`: pure `build_report(...)` and text/HTML renderers.
- `cli.py::_daily_report`: load config + holdings -> fetch -> build -> print/send.
- Workflow writes two secrets (`US_INVEST_PORTFOLIO_YAML`, `US_INVEST_HOLDINGS_JSON`) to a temp
  folder and runs `python -m us_invest email`. The public business cache uses `actions/cache`.
- `PriceMetrics` keeps the latest close but not its date.

Constraints: the runner is fresh each day. `record` and `deposit` edit the local `holdings.json`.
The report logic should stay pure and testable.

## Goals / Non-Goals

**Goals**
- One place you can edit from a phone, used by the scheduled job.
- A durable P/E history and flag history that you can read and fix by hand.
- Every new number can say "data missing" instead of guessing.

**Non-Goals**
- News, weekly email, India + US view, selling advice, predictions.
- Making `record` and `deposit` write to the sheet (later change).
- Replacing the local-file mode. It stays for running on your Mac without a sheet.

## Decisions

1. **Sheet layout (one spreadsheet, six tabs).** Header row required; extra columns ignored.

   | Tab | Columns | Who edits |
   |---|---|---|
   | `Targets` | `symbol`, `weight_pct` (includes a `CASH` row) | You |
   | `Holdings` | `symbol`, `shares` | You |
   | `Settings` | `key`, `value` (`cash_usd`, `monthly_budget_usd`, `holdings_updated_on`, plus the existing plan settings with defaults) | You |
   | `PE_History` | `date`, `symbol`, `forward_pe` | The job (you may fix values) |
   | `Flags_Last` | `key`, `text`, `run_date` | The job (replaced each send) |
   | `Run_Log` | `run_date`, `flag_count`, `data_quality`, `sent` | The job (append) |

   Reason: one row per fact is easy to read, chart and fix by hand. Keys/values in `Settings`
   mirror the YAML keys, so existing validation is reused.

2. **Source selection.** If `GOOGLE_SHEET_ID` is set, use the sheet; otherwise use the local
   files as today. Reason: keeps the Mac workflow and tests working without Google. The
   workflow always sets the sheet.

3. **`us_invest/sheet.py` is a thin I/O layer; parsing is pure.** Functions:
   `read_inputs(client) -> (targets, budget, settings, holdings_dict)` returns the same shapes
   `load_config` and `load_holdings` return, so `build_report` and `make_plan` do not change.
   Parsing and validation are pure functions over lists of rows, tested without Google.
   `holdings_dict` is built with `positions`, `cash_usd` and a single synthetic trade dated
   `holdings_updated_on` so the existing freshness flag works unchanged.

4. **Strict validation with clear errors.** Blank, text in a number cell, negative shares, an
   unknown tab, a missing header, and targets not summing to 100 all raise an error naming
   tab, row and field. Commas and `$` signs are rejected, not guessed. A blank `shares` cell
   is an error (not zero), so a half-typed row is caught.

5. **Auth.** Service account JSON in `GOOGLE_SERVICE_ACCOUNT_JSON` (workflow) or a file path
   in `GOOGLE_SERVICE_ACCOUNT_FILE` (local). Scope `https://www.googleapis.com/auth/spreadsheets`
   only. Libraries: `gspread` and `google-auth`. The key is never printed. The sheet is shared
   with the service account email as Editor.

6. **Write rules.** Reads happen for `check`, `email` and `email --dry-run`. Writes happen only
   in a real `email` run and only after `send_report` succeeded:
   `Flags_Last` is replaced, `PE_History` upserted by (date, symbol), `Run_Log` appended.
   Order inside a send run: build report -> send -> write. If the send fails, nothing is written,
   so the next run still treats the flags as new. If a write fails after a send, exit non-zero
   (so GitHub notifies) and do not resend. Reason: no hidden state change from a dry run, and
   no half-recorded day.

   P/E history is appended after the send too. Trade-off: a day with a failed send has no P/E
   row. That is acceptable: the history needs 60 days, not every day.

7. **Stable flag keys.** `build_report` returns `Flag(key, text)`. Keys such as
   `below_200dma:NVDA`, `overweight:NVDA`, `pe_high:NVDA`, `earnings_soon:NVDA`,
   `stale_prices`. Comparing key sets against `Flags_Last` gives new, continuing, cleared. Text
   can change as numbers move without making a "new" flag. Existing flag texts stay identical.

8. **P/E history is recorded, not fetched.** yfinance has no history of forward P/E and a rebuilt
   one would be a guess. Flag only with at least 60 saved dates for the stock, comparing with
   the median of the last 365 days of saved values. Trailing P/E and paid data sources are out
   of scope here. The report shows "building history (N days)" until then.

9. **Look-through exposure from `Ticker.funds_data.top_holdings`.** For each ETF in the
   portfolio: total for stock S = direct weight + sum over ETFs of (ETF portfolio weight x S
   weight in ETF). Only top holdings are known, so it is labelled "at least". ETF holdings are
   cached with the weekly business cache (public data).

10. **Earnings date from `Ticker.calendar`.** Accept a list or single date, ignore past dates;
    compare with today's date each run (cached data, current comparison).

11. **INR view.** Fetch `INR=X` through the existing price function. Show value in INR, the rate,
    and the ~5-day change.

12. **Price as-of date.** Add `as_of: date | None` to `PriceMetrics` from the last history row.
    Report-level as-of is the most common latest date. Before the report date -> stale flag.

13. **Data-quality line.** Symbols with a price, symbols with business data, and missing fields
    among displayed metrics, in one line, also stored in `Run_Log`.

14. **Failure isolation.** New optional fetches (earnings, ETF holdings, INR, history read) turn
    into "data missing" or "history unavailable" on failure and never stop the report.
    Input failures (sheet unreadable or invalid) are different: they stop the run, because a
    report from wrong holdings is worse than none.

15. **Seeding.** `python -m us_invest sheet init` creates the six tabs with headers and fills
    `Targets`, `Holdings` and `Settings` from the local files. It refuses to overwrite a tab that
    already has data unless `--force` is given.

16. **Workflow.** Remove the two holdings secrets and the "Prepare private portfolio inputs"
    step. Add `GOOGLE_SHEET_ID` and `GOOGLE_SERVICE_ACCOUNT_JSON`. Keep the public business cache
    step. Permissions stay `contents: read`.

## Risks / Trade-offs

- **Your holdings are stored in Google.** A privacy choice you made. Mitigation: share the sheet
  with only yourself and the service account; use the narrow Sheets scope.
- **A long-lived key in GitHub.** If leaked, someone can read and edit that one sheet. Mitigation:
  one service account used for nothing else, access to one sheet, key rotation steps in the README.
- **Hand edits can break the job.** A typo stops the run (by design, with a clear message).
  Mitigation: precise error text; the failed run notifies you; `Settings` and `Targets` get a
  short "how to edit" note in the README.
- **Sheets API limits and outages.** Reads happen once per run, so quota is not a concern. An
  outage fails the run. That is intentional for inputs.
- **Two sources of truth.** The local `holdings.json` and the sheet can disagree, and `record` and
  `deposit` only change the local file. Mitigation: documented clearly; when a sheet is configured,
  the CLI prints which source it used; a follow-up change can add sheet writes to those commands.
- **`holdings_updated_on` is easy to forget.** It drives the stale-holdings flag. Mitigation:
  the missing-date flag; the README says to set it when you edit holdings.
- **Forward P/E from Yahoo can jump** when analysts update. The 30% rule is a prompt to look, not
  a signal to act, and the wording says so.
- **Top-holdings is partial,** so look-through is a lower bound ("at least").
- **First days show many "new" flags** because `Flags_Last` is empty. The no-previous-run notice
  covers this.
- **Longer report.** Keep new sections short and flags first.

## Migration

1. Create the Google Cloud project, enable the Sheets API, create the service account and key.
2. Create the sheet and share it with the service account email.
3. Run `python -m us_invest sheet init` locally to fill the tabs from `data/us_invest/`.
4. Add the two new GitHub secrets, then run the workflow by hand and compare with the old email.
5. After one good run, delete the two old secrets.

## Open Questions

- None that block the build. Decided: sheet is the single source in CI, `record`/`deposit` stay
  local for now, history needs 60 days, P/E gap is 30%, earnings window is 7 days.

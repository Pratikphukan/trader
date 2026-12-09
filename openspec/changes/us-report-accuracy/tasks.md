# Tasks

## 1. Flag keys and flag diff (pure logic)

- [x] 1.1 Add a `Flag(key, text)` type and change `build_report` to return flags with stable keys, keeping existing flag texts identical; verify the existing `tests/test_us_daily_report.py` passes unchanged
- [x] 1.2 Add pure `diff_flags(previous_keys, current_flags)` returning new, continuing and cleared; verify one test per spec scenario, including no previous flags and same key with changed text
- [x] 1.3 Render the grouped flags ("New since last run", "Still active", "Cleared") in text and HTML; verify tests that grouping appears and "Nothing needs attention." still shows when there are no flags

## 2. Price date and data quality

- [x] 2.1 Add `as_of` to `PriceMetrics` from the last history row; verify tests with a fake history, including an empty one
- [x] 2.2 Add the report-level "Prices as of" line and the stale-prices flag when the date is before the report date; verify tests for current prices and a holiday-style gap
- [x] 2.3 Add the data-quality line (symbols with prices, with business data, missing fields); verify a test with one missing symbol and one missing field

## 3. Sheet input and validation

- [x] 3.1 Add `us_invest/sheet.py` with pure parsers for the `Targets`, `Holdings` and `Settings` rows returning the same shapes as `load_config` and `load_holdings`; verify tests with sample rows
- [x] 3.2 Add strict validation with errors naming tab, row and field (blank, text in number cell, negative shares, missing header, targets not summing to 100, `$` or commas); verify one test per case, and that blank is never treated as zero
- [x] 3.3 Build the holdings dict with `holdings_updated_on` as a single synthetic trade date so the existing stale-holdings flag works unchanged; verify tests for a recent, an old, and a missing date
- [x] 3.4 Add the Google client setup using `GOOGLE_SERVICE_ACCOUNT_JSON` or `GOOGLE_SERVICE_ACCOUNT_FILE` with only the Sheets scope; add `gspread` and `google-auth` to `requirements.txt`; verify tests with a fake client, and that a missing or invalid credential error never prints the credential
- [x] 3.5 Wire source selection in `cli.py`: sheet when `GOOGLE_SHEET_ID` is set, local files otherwise, and print which source was used; verify tests for both paths and that an unreadable sheet fails the run with no email

## 4. Sheet history, flags and log

- [x] 4.1 Add read and write helpers for `PE_History`, `Flags_Last` and `Run_Log` (upsert by date and symbol, replace `Flags_Last`, append `Run_Log`); verify tests with a fake worksheet, including a same-day rerun keeping one row
- [x] 4.2 Add the P/E rule: median of the last 365 days, 60-day minimum, more than 30% above flags `pe_high:SYMBOL`, otherwise "building history (N days)"; verify tests at 59 days, 60 days, exactly 30%, above it, and for an ETF or missing value
- [x] 4.3 Make `check` and `email --dry-run` read-only for the sheet, and make a real `email` write only after a successful send (flags replaced, P/E upserted, run log appended); verify tests that a dry run makes no write, a failed send makes no write, and a write failure after a send exits non-zero without resending
- [x] 4.4 Show history status in the report table and "history unavailable" when the history tab cannot be read; verify the renderers and a test where the history read raises and the report is still built

## 5. Look-through exposure, earnings and INR

- [x] 5.1 Add ETF top-holdings fetch (cached with the weekly business data) and a pure `look_through_weights`; verify tests with a fake holdings table, an ETF with no data, and a stock held directly and through an ETF
- [x] 5.2 Show direct and "at least" total weights in the report; verify the label appears and missing data shows "data missing", not zero
- [x] 5.3 Add next-earnings-date fetch (list, single date, past date, missing) and the 7-day flag; verify one test per shape and for the boundary day
- [x] 5.4 Add USD/INR fetch and the INR value line with the ~5-day rate change; verify tests for a rate present and a rate missing (USD still shown)
- [x] 5.5 Make each optional fetch fail safely; verify a test where all of them raise and the report is still built

## 6. Setup helper, workflow and docs

- [x] 6.1 Add `python -m us_invest sheet init` to create the six tabs with headers and fill `Targets`, `Holdings` and `Settings` from local files, refusing to overwrite a tab with data unless `--force`; verify tests with a fake client for create, fill and refuse
- [x] 6.2 Update `.github/workflows/us-daily-report.yml`: remove the two holdings secrets and the "Prepare private portfolio inputs" step, add `GOOGLE_SHEET_ID` and `GOOGLE_SERVICE_ACCOUNT_JSON`, keep the public cache step; verify the workflow parses and no step prints secrets
- [x] 6.3 Add the README setup guide (Cloud project, Sheets API, service account, sharing, secrets, tab layout, how to edit, key rotation, the `holdings_updated_on` note, and that `record` and `deposit` still edit the local file); verify each documented command runs as written
- [x] 6.4 Add a test that scans workflow output and the report email for credentials and sheet contents that should stay private, using fake values; verify it fails if a value is leaked

## 7. Integration check

- [ ] 7.1 Create the real sheet, run `sheet init`, add the new secrets, run the workflow by hand twice, and confirm the second email shows new, still-active and cleared groups, the price date, the INR line, "building history", and rows in `PE_History`, `Flags_Last` and `Run_Log`; confirm the monthly plan matches the previous version
- [ ] 7.2 Edit a holding in the sheet from your phone, run the workflow, and confirm the email weights change; then delete the two old secrets

# Proposal

## Why

The daily US report works, but:

- **Holdings go stale.** After every buy you must paste new JSON into a GitHub secret by
  hand. If you forget, the email shows old weights.
- **The same flags repeat every day,** so new problems are easy to miss.
- **A forward P/E of 30 means nothing** without knowing what is normal for that stock.
- **The real big-tech share is hidden.** MSFT, GOOGL and NVDA are also inside SPY and QQQ.
- **The report does not say which day its prices are from.** On a US holiday it quietly shows
  the last trading day as if it were today.
- **Nothing warns about earnings dates,** when prices can jump.
- **The portfolio is in USD,** but the money is in INR.

This change moves your data into a Google Sheet you can edit from your phone, and uses that
sheet to make the report more accurate. It adds no trading and no predictions.

## What Changes

- **Google Sheet as the data home.** The scheduled job reads holdings, cash, target mix and
  settings from a sheet, and writes back the P/E history, the last run's flags, and a run log.
  You edit a cell and the next run uses it.
- **Changes since the last run.** Flags are grouped as new, still active and cleared.
- **P/E against its own history.** Each run appends today's forward P/E per stock to the sheet.
  After 60 days of data, a stock is flagged when it is far above its own median. Before that
  the report says "building history (N days)".
- **Look-through exposure.** Estimated real share of each target stock including what SPY and
  QQQ hold, labelled "at least".
- **Earnings calendar.** Next earnings date per stock, flagged when within 7 days.
- **INR view.** Total value in INR with the USD/INR rate and its recent move.
- **Price as-of date and data quality.** Show the date of the prices, flag older prices, and add
  one data-quality line.
- **One-time setup helper.** `python -m us_invest sheet init` creates the tabs and fills them
  from your current local files.

**BREAKING** (for the scheduled workflow): it no longer reads the `US_INVEST_PORTFOLIO_YAML` and
`US_INVEST_HOLDINGS_JSON` secrets. It needs `GOOGLE_SHEET_ID` and
`GOOGLE_SERVICE_ACCOUNT_JSON` instead. If the sheet cannot be read, the run fails and GitHub
notifies you. It never falls back to old data.

The monthly plan logic and the read-only guarantee are unchanged.

## Capabilities

### New Capabilities
- `us-report-accuracy`: extra context, comparisons and data-quality checks in the daily US report,
  plus the Google Sheet as the source of holdings and the store for history, flags and log.

### Modified Capabilities
<!-- None under openspec/specs/ yet. The earlier change us-daily-email-report is not archived, so its secrets-based input is replaced here. -->

## Impact

- Code: new `us_invest/sheet.py` (read, write, validate, init), `us_invest/history.py` (pure
  history and flag-diff logic), changes in `metrics.py`, `report.py`, `cli.py`, tests.
- Dependencies: `gspread` and `google-auth` added to `requirements.txt`.
- Workflow `.github/workflows/us-daily-report.yml`: new secrets, old two removed, sheet used.
- Google side: a Cloud project, the Sheets API turned on, a service account, and the sheet shared
  with that account (setup steps go in the README).
- Privacy: your holdings now live in Google. The sheet is shared only with you and the service
  account. The service account key is a long-lived secret in GitHub.
- The public business-metric cache stays in the GitHub Actions cache. It is rebuildable.
- Out of scope: news summaries, weekly summary email, combined India + US view, selling advice,
  making `record` and `deposit` write to the sheet (they keep editing the local file for now).

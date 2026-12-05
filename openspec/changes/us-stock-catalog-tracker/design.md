# Design: US stock catalog tracker

## Context

The repository is a Python Groww/NSE trading project. Its existing broker implementation uses NSE cash-market symbols. The new tracker should remain isolated from order execution and should not treat that existing Groww integration as a US-market data API.

The Groww page inspected in the browser showed a "Popular US Stocks & ETFs" subset and no bulk-add control. Groww's current product material advertises a catalog of 10,000+ US symbols, so a full-universe implementation depends on finding documented catalog and quote sources that can cover that scale.

## Proposed shape

- Add a separate `trader/us_tracker/` package and CLI entry point; do not route US symbols through `GrowwBroker` or `Engine`.
- Use Massive's documented active US stocks reference endpoint for the broad market universe and its grouped daily bars endpoint for post-close prices. Both are separate from Groww's trading API. Massive's catalog is not a Groww-supported-instrument list, so each row reports Groww membership as `unknown`.
- Store normalized catalog metadata and daily quote snapshots in SQLite. The CLI supports refresh, search/sort, and CSV export.
- Publish the latest full snapshot to a private Google Sheet using the same OAuth + `gspread` pattern as MFHelper. The Sheet is a latest snapshot, not an unlimited daily archive. SQLite retains a rolling 180 calendar days so a 90-session watchlist screen can reuse history; Actions cache preserves the working state between scheduled runs but is not permanent archival storage.
- Run a refresh through GitHub Actions at `30 5 * * TUE-SAT` UTC with `workflow_dispatch`. This lands after midnight in New York under both standard and daylight time, when the previous session's EOD data is available on Massive's free Stocks Basic plan.
- Store the Massive key and Google OAuth client/token as Actions secrets. Grant only `contents: read`; do not publish Pages or commit market data.
- Make partial catalog/quote coverage visible; provider failures must not produce apparently complete output.

## Data-source gate

Before implementing a provider, verify:

1. Label Massive's ticker list as a broad US-market universe, not an exact Groww universe.
2. Confirm the selected Massive plan permits this personal use and storage before relying on it.
3. Use the grouped daily EOD endpoint rather than one request per symbol, and respect the plan's rate limit while paging the catalog.
4. Keep source/session timestamps and mark omitted bars unavailable.

If Groww does not provide a documented full catalog or quote API for this use, the tracker needs a third-party provider or a user-supplied catalog file. The selected provider may not be invented or silently assumed.

## Open decisions

- Exact Groww listing membership: pending a documented Groww list/API or a user-supplied export. No authenticated-page scraping is planned.
- Massive API key and Google OAuth secrets: user must configure them in the private GitHub repository before the cloud workflow can run.
- Snapshot retention: latest snapshot in Sheets; 180 calendar days in SQLite / GitHub Actions cache, which GitHub may evict.
- Alerts: not included until requirements are clear.

## Risks

- The exact Groww catalog is not currently available in documented public material; the delivered catalog may include securities Groww does not support and omit no Groww guarantee.
- Massive's plan access, rate limits, and terms may change.
- US market holidays and daylight-saving shifts affect schedules; use a maintained exchange calendar.
- USD prices and INR value differ with FX movement; display currency clearly and do not imply INR returns unless FX is also sourced.

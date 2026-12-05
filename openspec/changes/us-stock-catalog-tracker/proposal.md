# Track the US stock market for Groww research

## Why

Groww's US Stocks product covers a large catalog, while its published pages expose only examples and its documented trading API is for Indian exchanges. The user wants to monitor every US stock and ETF listed on Groww. This change builds a separate, read-only US-market tracker, while making the exact Groww-membership gap visible until Groww provides a documented complete list or the user supplies one.

## What Changes

- Add a read-only US market tracking capability, separate from the existing NSE trading engine.
- Import and maintain a broad active US stock-market catalog, including symbol metadata and source/refresh timestamps; label Groww membership as unknown unless verified from a Groww source.
- Capture one price snapshot per day after the US market close, with quote freshness and coverage visible.
- Provide searchable and sortable output plus CSV export, and refresh a private Google Sheets latest-snapshot tab.
- Run the refresh as a scheduled GitHub Actions workflow, with a manual workflow-dispatch option.
- Keep catalog and quote providers behind adapters so the implementation can use documented, permitted sources.
- Do not place orders, move funds, or make changes to the user's Groww account.

## Capabilities

### New Capabilities

- `us-market-tracker`: Import the full Groww-supported US catalog, collect daily post-close price snapshots, and let the user inspect/export the results.

### Modified Capabilities

- None.

## Decisions

- Refresh cadence: once daily after the US market close.
- Scheduler: GitHub Actions, matching the `mfhelper` pattern; no always-on Mac process.
- Initial interface: CLI, CSV export, and a private Google Sheets latest-snapshot tab.
- Catalog and daily EOD bars: Massive US stocks APIs; broad US coverage, not Groww-specific membership.
- Scheduler: GitHub Actions at 05:30 UTC Tue-Sat, after EOD bars become available on the free EOD plan.

The tracker must report that Groww membership is unverified. It must not label a broad third-party US universe as the exact Groww catalog.

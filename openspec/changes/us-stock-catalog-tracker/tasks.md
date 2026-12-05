# Tasks

## 1. Resolve provider and scheduling constraints

- [ ] 1.1 Obtain a documented complete Groww catalog source or user-supplied export; until then keep Groww membership explicitly unknown.
- [x] 1.2 Select Massive's broad US ticker reference and grouped EOD bar APIs; document EOD timing and the free-plan 5 requests/minute catalog pagination limit.
- [x] 1.3 Use a latest-snapshot Google Sheet and a cached SQLite history; document that Actions cache is not permanent archival storage.
- [x] 1.4 Document that Massive's broad US universe is not an exact Groww listing.

## 2. Build the read-only tracker

- [x] 2.1 Define normalized catalog and daily-bar models.
- [x] 2.2 Add SQLite storage for catalog metadata and daily quote snapshots.
- [x] 2.3 Implement Massive catalog refresh and expose Groww membership as unknown.
- [x] 2.4 Implement grouped EOD quote refresh, rate limiting, missing-quote rows, and coverage summaries.
- [x] 2.5 Add CLI search/sort, CSV export, and private Google Sheets publishing.
- [ ] 2.6 Add tests for provider/storage behavior and read-only boundaries.
- [x] 2.7 Add a GitHub Actions workflow scheduled after US EOD, with `workflow_dispatch`, fixed UTC timing, and read-only repository permissions.

## 3. Verify and document

- [ ] 3.1 Run the first live provider refresh after the user configures a Massive API key.
- [x] 3.2 Document setup, provider configuration, daily cadence, costs, and limitations.
- [x] 3.3 Keep the tracker package isolated from broker/order code; it only reads market data and writes the local DB/Sheet.
- [ ] 3.4 Run the workflow after the user adds Massive and Google OAuth secrets, then verify the Sheet output.

## 4. Build a US watchlist screen

- [x] 4.1 Add a configurable dollar-volume filter, momentum ranking, and volatility metric for US symbols.
- [x] 4.2 Filter by a user-supplied Groww symbol CSV; require an explicit flag before using the unverified broad US catalog.
- [x] 4.3 Refresh the latest session and support an explicit, provider-throttled historical backfill for the lookback window.
- [x] 4.4 Save the ranked CSV and print a reviewable, paste-ready symbol tuple.
- [ ] 4.5 Add tests for ranking, CSV filtering, provider coverage, and insufficient history.

# US market tracker Specification

## ADDED Requirements

### Requirement: Make catalog coverage explicit

The tracker MUST retain each symbol's identity and available metadata, including the provider and catalog refresh time. It MUST expose active-symbol count and source scope. A third-party US-market catalog MUST NOT be represented as the exact set of instruments supported by Groww unless membership is verified from a Groww source or a user-supplied verified export.

#### Scenario: Broad US catalog refresh

- **WHEN** a catalog refresh succeeds from the Massive US stocks reference API
- **THEN** the tracker stores active symbols and metadata with a refresh timestamp
- **AND** labels the source scope as broad US market coverage with Groww membership unknown

#### Scenario: Groww membership is not verified

- **WHEN** no documented complete Groww catalog or verified export is configured
- **THEN** the tracker marks Groww membership as unverified
- **AND** does not present the broad US catalog as the exact Groww-supported universe

### Requirement: Capture daily post-close price snapshots without trading

The tracker MUST collect one end-of-day price snapshot per active catalog symbol per US trading session. Each quote MUST include symbol, price, USD currency, session date, source timestamp, retrieval timestamp, and any available daily change fields. The tracker MUST mark unavailable quotes instead of substituting fabricated prices.

#### Scenario: Daily quote snapshot captured

- **WHEN** the scheduled post-close refresh runs and a quote is available
- **THEN** the tracker stores the quote with its source and timestamps
- **AND** makes it available for filtering, sorting, and export

#### Scenario: Quote is missing or stale

- **WHEN** the quote source omits a symbol or its data exceeds the configured freshness window
- **THEN** the tracker marks that symbol stale or unavailable
- **AND** shows the coverage gap in the run summary

### Requirement: Read-only Groww relationship

The tracker MUST NOT submit buy or sell orders, initiate deposits or withdrawals, or change Groww account settings. Tracking data MUST be read from approved data sources and MUST NOT depend on silently scraping an authenticated page.

#### Scenario: Tracking run completes

- **WHEN** a catalog or quote refresh runs
- **THEN** it only reads permitted market-data/catalog sources and updates local tracking data
- **AND** performs no financial transaction or Groww account mutation

### Requirement: Inspect and export tracking data

The user MUST be able to search and sort tracked symbols, export the latest snapshot as CSV, and publish the latest full snapshot to a private Google Sheet. The interface MUST show the selected daily cadence, session date, catalog source scope, and quote coverage. The Google Sheet MUST remain a latest-snapshot view; it MUST NOT be publicly published by the scheduled workflow.

#### Scenario: User reviews a snapshot

- **WHEN** the user opens or exports the latest snapshot
- **THEN** symbols can be searched and sorted by supported quote fields and exported as CSV
- **AND** the latest snapshot identifies its session date, source scope, and quote coverage in the CLI and Google Sheet

### Requirement: Build a US liquidity and momentum watchlist

The watchlist screen MUST apply a configurable average daily dollar-volume floor and rank surviving symbols by trailing historical price momentum. It MUST report the lookback length, liquidity threshold, and historical volatility. It MUST NOT place orders or present the ranking as a prediction. When Groww membership is not verified, the command MUST require an explicit opt-in to screen the broader US universe and label the output accordingly. A user-supplied Groww symbol CSV MAY be used to restrict the screen.

#### Scenario: User supplies a Groww symbol list

- **WHEN** a CSV with a `symbol` or `ticker` column is supplied
- **THEN** the screen ranks only symbols that match the active US catalog and reports any symbols absent from the quote provider's catalog

#### Scenario: Groww membership is not verified

- **WHEN** no Groww symbol CSV exists and the user does not allow unverified screening
- **THEN** the command explains that a Groww-verified list is needed
- **WHEN** the user explicitly allows unverified screening
- **THEN** the command uses the broad US catalog and labels its output as not Groww-verified

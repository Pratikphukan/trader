# Spec Delta

## Purpose

Collect and evaluate reported annual financials for a manually selected batch of S&P 500 stocks.

## ADDED Requirements

### Requirement: Stable constituent universe and manual batches

The collector SHALL use a versioned, ordered S&P 500 constituent snapshot with tickers and CIKs. It SHALL accept one inclusive batch of up to 50 positions per run. The GitHub Actions workflow SHALL be triggered only by `workflow_dispatch` and SHALL NOT have a schedule.

#### Scenario: Select a batch

- **WHEN** a user selects positions 51–100 in the workflow
- **THEN** only those positions from the recorded universe version are collected
- **AND** the run reports the selected range and universe version

#### Scenario: Invalid or short list

- **WHEN** a selected range is empty, out of bounds or invalid
- **THEN** the workflow fails before making SEC requests
- **AND** a nonempty final batch may contain fewer than 50 stocks

### Requirement: Reported annual financials

The collector SHALL retrieve up to five distinct completed annual fiscal periods from SEC Company Facts for supported US GAAP issuers. It SHALL select annual duration facts from 10-K or 10-K/A filings, retain filing provenance and units, and prefer the latest valid restatement for the same period.

#### Scenario: Multiple filings for one year

- **WHEN** an annual fact is repeated or restated in a later filing
- **THEN** the collector selects the latest valid fact for that fiscal period
- **AND** it does not count the period twice

#### Scenario: Missing or unsupported fact

- **WHEN** a required fact is absent, ambiguous or in an incompatible currency
- **THEN** the value remains unknown
- **AND** the collector reports the reason without treating it as zero

#### Scenario: No annual filing facts

- **WHEN** a successful SEC response has no 10-K or 10-K/A facts
- **THEN** the collector logs the issuer as Unknown and continues without failing the run
- **AND** it preserves any existing records

### Requirement: Financial health calculation

The collector SHALL calculate free cash flow as operating cash flow minus positive capital expenditure. A company SHALL pass only when net income is positive in five of five years, operating cash flow is positive in at least four of five years, free cash flow is positive in at least four of five years and latest free cash flow is positive.

#### Scenario: Complete passing history

- **WHEN** all five comparable years are available and all four checks pass
- **THEN** the result is Pass and includes the count for each check

#### Scenario: Complete history fails a check

- **WHEN** five comparable years are available and at least one check fails
- **THEN** the result is Review and identifies the failed checks

#### Scenario: Incomplete history

- **WHEN** fewer than five complete comparable years are available
- **THEN** the result is Unknown and identifies the missing data

#### Scenario: Financial company

- **WHEN** the constituent snapshot identifies a bank, insurer or other financial company
- **THEN** the collector uses the financial sector checks where defined
- **AND** industries without a profile receive Separate review

### Requirement: Safe repeatable storage

The collector SHALL store annual observations separately from daily indicator history, keyed by CIK and fiscal period end. It SHALL preserve valid stored values when a fetch fails or returns incomplete data.

#### Scenario: Repeat run

- **WHEN** the same batch is run again with the same filings
- **THEN** annual records are updated without duplicates

#### Scenario: SEC failure

- **WHEN** a request fails after bounded retries
- **THEN** the run reports the affected company
- **AND** previously valid records remain intact

#### Scenario: Database failure

- **WHEN** a database write fails
- **THEN** the collector logs the affected issuer and the run fails
- **AND** successful writes for other issuers remain intact

### Requirement: Responsible access

The collector SHALL identify its requests with a configured SEC contact User-Agent, throttle requests below the SEC limit and avoid logging credentials.

#### Scenario: Missing configuration

- **WHEN** the SEC contact or database connection is not configured
- **THEN** the job exits with a clear message before collection
- **AND** no secret value appears in logs


### Requirement: Fiscal dates and shared issuers

Consecutive annual period ends SHALL be 350 to 380 days apart, including 52/53-week fiscal years. The collector SHALL discard conflicting-start periods before choosing the latest five. It SHALL process each CIK at most once per batch and use a stable canonical ticker for shared CIKs.

#### Scenario: Shared share classes

- **WHEN** two selected tickers share a CIK
- **THEN** the collector writes the issuer once and reports the duplicate as skipped

#### Scenario: Invalid capex restatement

- **WHEN** the latest filed capex is negative
- **THEN** the value is unknown and the older positive fact is not substituted

#### Scenario: Optional revenue

- **WHEN** revenue is missing but the health fields are complete
- **THEN** a later filing can update the health fields

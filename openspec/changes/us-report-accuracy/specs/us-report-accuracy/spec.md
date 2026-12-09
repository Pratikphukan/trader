## ADDED Requirements

### Requirement: Holdings, targets and settings come from a Google Sheet
When a sheet is configured, the system SHALL read holdings, cash, target mix and settings from
it instead of local files. A change to a cell SHALL be used by the next run.

#### Scenario: Sheet configured
- **WHEN** `GOOGLE_SHEET_ID` and credentials are set
- **THEN** holdings, targets, cash, monthly budget and plan settings are read from the sheet

#### Scenario: Sheet not configured
- **WHEN** no sheet is configured
- **THEN** the system reads the local files as before

#### Scenario: Invalid cell value
- **WHEN** a required cell is blank, non-numeric, or a share count is negative
- **THEN** the run stops with an error naming the tab, the row and the field
- **AND** does not guess or treat the value as zero

#### Scenario: Targets do not add up
- **WHEN** target weights in the sheet do not add up to 100
- **THEN** the run stops with the same error the local files give

#### Scenario: Sheet cannot be read
- **WHEN** the sheet is unreachable or access is denied
- **THEN** the run fails with a clear message
- **AND** no email is sent from old or partial data

### Requirement: Dry runs and checks never write to the sheet
The `check` command and `email --dry-run` SHALL read the sheet but never write to it.

#### Scenario: Dry run
- **WHEN** `email --dry-run` or `check` finishes
- **THEN** no row in the sheet has been added or changed

### Requirement: History and run log are written only after a successful send
The `email` command SHALL append P/E history and run log, and replace the stored last flags,
only after the email was sent.

#### Scenario: Email sent
- **WHEN** the email is sent
- **THEN** today's flags replace the stored last flags
- **AND** a run log row is added with the date, flag count and data-quality line

#### Scenario: Email fails
- **WHEN** sending fails
- **THEN** the stored last flags are not changed
- **AND** the next run still treats those flags as new

#### Scenario: Writing to the sheet fails after a send
- **WHEN** the email was sent but a sheet write fails
- **THEN** the run reports the failure and exits non-zero so GitHub notifies the owner
- **AND** the sent email is not retried

### Requirement: Flags show what changed since the last run
The report SHALL group flags as new, continuing and cleared compared with the stored last flags.

#### Scenario: A flag appears for the first time
- **WHEN** a flag is present now and was not stored last time
- **THEN** it is listed under "New since last run"

#### Scenario: A flag continues
- **WHEN** a flag is present now and was stored last time
- **THEN** it is listed under "Still active"

#### Scenario: A flag is gone
- **WHEN** a flag was stored last time and is not present now
- **THEN** it is listed under "Cleared since last run"

#### Scenario: No previous flags
- **WHEN** no stored flags exist
- **THEN** all flags are listed as active
- **AND** the report says there is no previous run to compare with

#### Scenario: Flag text changes but the flag is the same
- **WHEN** the same flag appears with different numbers in its text
- **THEN** it is treated as continuing, not new

### Requirement: Forward P/E is compared with the stock's own history
The system SHALL append each run's forward P/E per single stock to the sheet and compare the
current value with that stock's own median.

#### Scenario: Enough history
- **WHEN** at least 60 days of saved values exist for a stock
- **AND** the current forward P/E is more than 30% above the median
- **THEN** a flag names the stock, the current value and the median

#### Scenario: Not enough history
- **WHEN** fewer than 60 days of saved values exist
- **THEN** the report shows "building history (N days)" for that stock
- **AND** raises no valuation flag

#### Scenario: One entry per day
- **WHEN** the job runs twice on the same date
- **THEN** the sheet keeps one P/E row per stock for that date

#### Scenario: ETFs and missing values
- **WHEN** the symbol is an ETF or its forward P/E is missing
- **THEN** no row is added and no valuation flag is raised for that run

#### Scenario: History unreadable
- **WHEN** the history tab cannot be read
- **THEN** the report shows "history unavailable"
- **AND** is still sent

### Requirement: Look-through exposure is shown
The report SHALL estimate the share of the portfolio in each target single stock, including what
the ETFs in the portfolio hold.

#### Scenario: ETF holds a target stock
- **WHEN** an ETF in the portfolio lists a target stock among its top holdings
- **THEN** the report shows that stock's direct weight and its estimated total weight

#### Scenario: Estimate is partial
- **WHEN** ETF holdings come only from a top-holdings list
- **THEN** the report labels the figure as "at least"

#### Scenario: ETF holdings unavailable
- **WHEN** an ETF's holdings cannot be fetched
- **THEN** the report shows "data missing" for look-through exposure, not zero

### Requirement: Upcoming earnings are shown
The report SHALL show the next earnings date for each single stock when available.

#### Scenario: Earnings soon
- **WHEN** a stock's next earnings date is within 7 days
- **THEN** a flag names the stock and the date

#### Scenario: Date unavailable
- **WHEN** the date cannot be fetched
- **THEN** the report shows "data missing" for that stock

### Requirement: Portfolio value is shown in INR
The report SHALL show total portfolio value in INR using the USD/INR rate, with the rate and its
recent change.

#### Scenario: Rate available
- **WHEN** the rate is fetched
- **THEN** the report shows value in INR, the rate, and its change over about a week

#### Scenario: Rate unavailable
- **WHEN** the rate cannot be fetched
- **THEN** the report shows "data missing" for the INR value and still shows USD values

### Requirement: Price date and data quality are visible
The report SHALL show the date of the prices used and one data-quality line.

#### Scenario: Prices are current
- **WHEN** the latest price date equals the report date
- **THEN** the report shows "Prices as of" that date with no stale flag

#### Scenario: Prices are older than the report date
- **WHEN** the latest price date is before the report date
- **THEN** a flag says the prices are from the earlier date (market closed or data delayed)

#### Scenario: Data-quality line
- **WHEN** the report is built
- **THEN** it states how many symbols had price data, how many had business data, and how many fields were missing

### Requirement: Holdings freshness comes from the sheet
The report SHALL use the holdings "last updated" date stored in the sheet for the existing
stale-holdings flag.

#### Scenario: Date present and old
- **WHEN** the date is more than 35 days before the report date
- **THEN** the existing stale-holdings flag is raised

#### Scenario: Date missing
- **WHEN** the sheet has no last-updated date
- **THEN** a flag says holdings freshness cannot be confirmed

### Requirement: Private data is protected
Holdings and credentials SHALL NOT be written to logs, the repository, the Actions cache or the
email beyond what the report intentionally shows.

#### Scenario: Workflow log
- **WHEN** the workflow runs
- **THEN** the log contains no share counts, cash, sheet contents or credentials

#### Scenario: Credentials missing
- **WHEN** the sheet is configured but credentials are missing or invalid
- **THEN** the error names the missing setting and never prints the credential

#### Scenario: Minimal access
- **WHEN** the service account connects
- **THEN** it requests only the Sheets scope, not Drive or any wider scope

### Requirement: Existing behavior is unchanged
The monthly plan, the read-only guarantee and the existing flags SHALL be unchanged.

#### Scenario: Report run
- **WHEN** the report is built from the same holdings
- **THEN** suggested orders equal the output of the existing plan
- **AND** the report never places orders

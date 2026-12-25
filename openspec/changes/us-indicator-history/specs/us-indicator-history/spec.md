## ADDED Requirements

### Requirement: Compute price-based indicators from daily prices
The system SHALL compute, for each tracked symbol, RSI (14), MACD (12, 26, 9) with its signal
line, volume ratio (latest volume divided by the 20-day average volume), beta against SPY over
one year, maximum drawdown over 60 days, and annualized 20-day volatility as a percentage. A value that lacks enough
history SHALL be empty, never an estimate.

#### Scenario: Enough history
- **WHEN** a symbol has a full year of daily prices
- **THEN** every indicator has a number

#### Scenario: New listing with short history
- **WHEN** a symbol has fewer rows than an indicator needs (for example, 30 rows for SMA 200)
- **THEN** that indicator is empty
- **AND** the other indicators that have enough rows are still computed

#### Scenario: Flat prices
- **WHEN** a symbol has no price changes in the RSI window
- **THEN** RSI is empty instead of dividing by zero

#### Scenario: Gains without losses
- **WHEN** the RSI window has gains and no losses
- **THEN** RSI is 100; when it has losses and no gains, RSI is 0

### Requirement: Store one row per date and symbol
The system SHALL keep an `indicator_history` table with one row per (date, symbol). A repeat
write for the same date and symbol SHALL replace the earlier row.

#### Scenario: First write
- **WHEN** the daily job runs and the table has no row for the price date and symbol
- **THEN** a row is added with the computed indicators and snapshot values

#### Scenario: Run twice on one day
- **WHEN** the job runs twice with the same latest price date
- **THEN** the table still has one row per symbol for that date
- **AND** price-based values are replaced by the later run
- **AND** a new non-empty snapshot value replaces its previous value

#### Scenario: Later same-day snapshot is missing
- **WHEN** a later run upserts a row for the same date with a missing forward P/E or target price
- **THEN** other row values are replaced by the later run
- **AND** the last non-empty forward P/E or target price remains stored

#### Scenario: Stale prices
- **WHEN** the latest price date is before the report date
- **THEN** the row uses the price date, not the report date
- **AND** no new fake row is added for a day without trading

### Requirement: Keep only the latest 60 rows per symbol
After each successful write, the system SHALL delete rows older than the latest 60 rows of each
symbol. It SHALL NOT delete anything when the write failed.

#### Scenario: Window is full
- **WHEN** a symbol has more than 60 rows after a successful write
- **THEN** the oldest rows are deleted and 60 remain

#### Scenario: Write failed
- **WHEN** the write fails
- **THEN** no rows are deleted

### Requirement: Backfill 60 days of price-based columns
On the first run for a symbol, the system SHALL fill the last 60 trading days of price-based
columns from the price history. Snapshot columns (forward P/E, analyst target price) SHALL stay
empty for those days.

#### Scenario: Empty table
- **WHEN** the table has no rows for a symbol
- **THEN** up to 60 rows are written for it, one per trading day, with price-based columns filled
- **AND** snapshot columns are empty

#### Scenario: Table already has history
- **WHEN** the table already has rows for a symbol
- **THEN** only the latest price date is written

#### Scenario: Newly added symbol
- **WHEN** a symbol is added to `Targets` later
- **THEN** its backfill runs on the next run without touching other symbols' rows

### Requirement: History sync runs separately before the email job
A dedicated history-sync job SHALL insert and update indicator rows before the email job starts.
The email job SHALL only read indicator history and SHALL run even when history sync is skipped
or fails.

#### Scenario: History sync succeeds
- **WHEN** the history-sync job completes successfully
- **THEN** its inserted and updated rows are available to the following email job
- **AND** the email job does not write indicator history

#### Scenario: History sync fails
- **WHEN** the history-sync job cannot connect or write
- **THEN** the email job still runs after the scheduled wait
- **AND** the report says history could not be saved without exposing the connection string or password

#### Scenario: Scheduled timing
- **WHEN** the workflow starts on its scheduled run at 02:45 IST
- **THEN** history sync runs first
- **AND** the email job waits until 03:00 IST if sync finishes earlier
- **AND** if GitHub starts the workflow late, email follows sync without another delay

#### Scenario: History secret missing
- **WHEN** `SUPABASE_DB_URL` is not set
- **THEN** the history-sync job is skipped without an error
- **AND** the email job still runs and reports history as not configured

#### Scenario: Email dry-run
- **WHEN** `email --dry-run` runs with `SUPABASE_DB_URL` configured
- **THEN** it may read history for rendering
- **AND** it does not insert or update database rows
- **AND** it sends no email and changes no Google Sheet row

### Requirement: The report never depends on the database
The system SHALL build and send the report even when the database is not configured or
unreachable.

#### Scenario: Secrets stay out of output
- **WHEN** any error is logged or shown
- **THEN** the text never contains the connection string or the password

### Requirement: Show the trend and clear events in the report
The report SHALL show one compact trend line per stock using the stored history, and SHALL raise
a flag only for a clear event: price crosses below the 200-day average, RSI above 70 or below
30, or volume ratio above 2.

#### Scenario: Trend line
- **WHEN** a symbol has a stored RSI from about ten trading days ago
- **THEN** its line reads like "RSI 54 (61 10d) · above 200d · MACD +1.20/+0.80 · volume 1.2x · beta 1.0 · DD60 -5% · vol20 20% ann."

#### Scenario: No earlier history
- **WHEN** a symbol has no stored value from ten days ago
- **THEN** the line shows only today's values and says "history building"

#### Scenario: Crossing the 200-day average
- **WHEN** the previous close was above the 200-day average and the latest close is below it
- **THEN** a flag says the symbol crossed below its 200-day average

#### Scenario: New listing
- **WHEN** a symbol has too little history for an indicator
- **THEN** the report says "not enough history" for it, not "data missing"

### Requirement: Keep the database private
The `indicator_history` table SHALL have Row Level Security enabled and SHALL NOT be readable
through any public API.

#### Scenario: Setup
- **WHEN** the table is created
- **THEN** Row Level Security is on
- **AND** the Data API is not used to reach it

## ADDED Requirements

### Requirement: Report shows portfolio and market metrics
The system SHALL produce a report for every symbol in the target mix (except CASH)
and for the portfolio as a whole.

#### Scenario: Per-stock metrics
- **WHEN** the report is built
- **THEN** each symbol shows its price, day change, week change, price relative to
  its 200-day average, drop from its 52-week high, and forward P/E
- **AND** shows its actual weight next to its target weight

#### Scenario: Market context
- **WHEN** the report is built
- **THEN** it shows the VIX level

#### Scenario: Data unavailable for a metric
- **WHEN** a metric cannot be fetched for a symbol
- **THEN** the report shows "data missing" for that metric
- **AND** does not omit the symbol or silently show a blank or zero

### Requirement: Report flags items that need attention
The system SHALL list flags at the top of the report. The thresholds used below
(5 percentage points for weight, `max_week_gain_pct` for weekly jump, 20% for
drop from the high, 35 days for stale holdings) are settings with these defaults.

#### Scenario: Weight above target
- **WHEN** a symbol's actual weight is more than 5 percentage points above its target
- **THEN** a flag names the symbol and both weights

#### Scenario: Price below long-term trend
- **WHEN** a symbol's price is below its 200-day average
- **THEN** a flag names the symbol

#### Scenario: Large weekly jump
- **WHEN** a symbol rose more than `max_week_gain_pct` over about a week
- **THEN** an informational flag names the symbol and the weekly change
- **AND** the flag uses the same `max_week_gain_pct` threshold as the existing plan
- **AND** when that symbol is an eligible buy, the plan's existing "Wait" note also skips it
- **AND** the report does not add or remove any order beyond what the existing plan outputs
- **AND** the report leaves the decision to the user

#### Scenario: Nothing to flag
- **WHEN** no flag applies
- **THEN** the report says there is nothing needing attention

### Requirement: Report includes this month's suggested buys
The report SHALL include the suggested orders from the existing monthly plan,
using the same rules, and SHALL state that it is not financial advice.

#### Scenario: Plan available
- **WHEN** the report is built with valid holdings
- **THEN** the suggested buys match the output of the `plan` command

### Requirement: Slow business metrics are refreshed weekly
Earnings growth, margins and debt figures SHALL be refreshed at most once per
week; price-based metrics SHALL be refreshed on every run.

#### Scenario: Daily run in the middle of the week
- **WHEN** the report runs and the business metrics are less than 7 days old
- **THEN** the cached business metrics are used and their age is shown

### Requirement: Email is sent over Gmail SMTP
The `email` command SHALL send the report as an HTML email with a plain-text
alternative, using Gmail SMTP with an app password.

#### Scenario: Successful send
- **WHEN** credentials and recipient are configured and the report is built
- **THEN** one email is sent to the recipient with the date in the subject

#### Scenario: Missing credentials
- **WHEN** the Gmail address, app password or recipient is not set
- **THEN** the command exits with a non-zero code and a clear message
- **AND** does not print the password

#### Scenario: Dry run
- **WHEN** the command is run with a dry-run option
- **THEN** it prints the report and sends nothing

### Requirement: Report runs on a daily schedule
A GitHub Actions workflow SHALL run the email command every weekday and SHALL
also be startable by hand.

#### Scenario: Scheduled run
- **WHEN** the weekday schedule fires
- **THEN** the workflow builds the report and sends the email

#### Scenario: Run fails
- **WHEN** fetching data or sending the email fails
- **THEN** the workflow run is marked failed so GitHub notifies the owner

### Requirement: Personal data stays out of the repository
Holdings and target mix SHALL NOT be committed. The workflow SHALL read them from
GitHub secrets and write them only to a temporary folder for the run.

#### Scenario: Workflow run
- **WHEN** the workflow starts
- **THEN** the holdings and target mix are written to a temporary folder from secrets
- **AND** no personal data appears in workflow logs

### Requirement: Report never trades
The report and email commands SHALL be read-only with respect to holdings and
brokers. They MUST NOT change `holdings.json` and MUST NOT place orders.

#### Scenario: Report run
- **WHEN** the report or email command finishes
- **THEN** the holdings file is unchanged

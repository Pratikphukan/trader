## ADDED Requirements

### Requirement: The HTML email is a single-column, email-safe layout
The HTML part of the daily report SHALL use table-based layout with inline styles only, a single
column no wider than 640px, and SHALL NOT contain scripts, external stylesheets, external images,
or external fonts.

#### Scenario: Safe markup
- **WHEN** the HTML is rendered
- **THEN** it contains no `<script>`, `<link>`, `<img>` or `@import`
- **AND** every style is written inline
- **AND** it declares UTF-8 so a saved preview displays non-ASCII characters correctly
- **AND** every opened `<tr>` and `<td>` tag has a matching closing tag

#### Scenario: All text is escaped
- **WHEN** a symbol, flag, or note contains `<`, `>` or `&`
- **THEN** it appears escaped in the HTML

### Requirement: Header shows value, INR and recent change
The email SHALL open with a header band showing the report date, the USD portfolio value, the INR
value with the USD/INR rate, and the prices-as-of date.

#### Scenario: Values available
- **WHEN** the value and the rate are available
- **THEN** the header shows the USD value, the INR value, and the prices-as-of date

#### Scenario: Value or rate missing
- **WHEN** the INR value or the rate is missing
- **THEN** the header shows "data missing" for that item and still renders

### Requirement: An action line summarizes what needs a decision
Below the header the email SHALL show one action box built only from existing report data: the
monthly plan's orders, the symbols with an overweight flag, and any data problem flag.

#### Scenario: Plan has orders and overweights
- **WHEN** the plan suggests orders and symbols are overweight
- **THEN** the box lists the orders and the overweight symbols and uses the warning colour

#### Scenario: Plan has no orders
- **WHEN** the plan suggests no orders
- **THEN** the box says no purchase is suggested

#### Scenario: Data problem
- **WHEN** a data-problem flag is present (portfolio unavailable, missing price, stale prices or stale holdings)
- **THEN** the box names the problem and uses the alert colour

#### Scenario: Nothing needs attention
- **WHEN** there are no plan orders, no overweight flags and no data problem
- **THEN** the box says nothing needs attention and uses the calm colour

### Requirement: Market data appears as chips
VIX and the 10-year yield SHALL appear as small chips with their level and change, each with an
up or down arrow.

#### Scenario: Change available
- **WHEN** a change value exists
- **THEN** the chip shows the level, the signed change and an arrow

#### Scenario: Change missing
- **WHEN** a change value is missing
- **THEN** the chip shows the level and "data missing" for the change

### Requirement: Flags are shown as badges grouped by importance
Flags SHALL keep the existing New, Still active and Cleared grouping and the existing grouped
wording, with a colour per importance level: overweight and data problems as the strongest,
price and earnings warnings next, and the 52-week and 200-day warnings as muted.

#### Scenario: Grouping unchanged
- **WHEN** flags are rendered
- **THEN** the text of each flag line matches the plain-text email

#### Scenario: No flags
- **WHEN** there are no flags
- **THEN** a calm "Nothing needs attention." line is shown

### Requirement: Each holding is a card with colour and weight bars
Each tracked symbol SHALL be shown as a card with price, day and week change, the 50-day and
200-day average distance, distance from the 52-week high, analyst target, fundamentals, next
earnings date, P/E history, and two weight bars: current and target.

#### Scenario: Gains and losses
- **WHEN** a change is positive or negative
- **THEN** it is shown in green or red with a sign and an arrow, so colour is not the only signal

#### Scenario: Weight bars
- **WHEN** weights are available
- **THEN** both bars use one shared scale across all cards
- **AND** a bar width is clamped between 0 and 100 percent
- **AND** the current bar uses the warning colour when it is more than 5 points above target
- **AND** bar fills have enough contrast against the track to be visible
- **AND** a zero-weight bar is labelled "0%"

#### Scenario: Missing values
- **WHEN** a value is missing
- **THEN** the card shows "data missing" in a muted style and still renders

#### Scenario: ETF
- **WHEN** the symbol is an ETF
- **THEN** the company fundamentals and analyst target show "n/a (ETF)" as in the text email

### Requirement: Existing report information is kept
The HTML SHALL still contain data quality, holdings last updated, business-metrics cache age,
history status, the earnings surprise summary, the monthly plan with its notes, and the
disclaimer that the report never places orders.

#### Scenario: Nothing lost
- **WHEN** the HTML is rendered
- **THEN** each item above appears

### Requirement: Earnings surprise outliers are qualified
The report SHALL average up to the latest four known quarterly EPS surprise percentages whose
absolute value is no greater than 50%. It SHALL list larger surprises with their dates as "check
source" and exclude them from the average. The beat tally SHALL still count every quarter with an
available result. If all known quarters are outliers, the report SHALL say that the average is
unavailable and list the quarters to check.

#### Scenario: Average with source-check outliers
- **WHEN** one or more of the latest four known quarter surprises is over 50% or below -50%
- **THEN** those quarters appear in the "check source" list with their date and surprise value
- **AND** those quarters are excluded from the average
- **AND** they remain included in the beat tally when results are available

#### Scenario: All known quarters need source checks
- **WHEN** every known quarter has an absolute surprise greater than 50%
- **THEN** the summary says the average is unavailable
- **AND** it lists the quarters to check

### Requirement: Other report behavior is unchanged
The subject line, portfolio and market calculations, plan and order calculations, saved flags,
history writes and sheet behavior SHALL remain unchanged. The text and HTML reports SHALL use the
same updated earnings surprise summary.

#### Scenario: Shared earnings summary
- **WHEN** the same report is rendered as plain text and HTML
- **THEN** both versions show the same earnings surprise average, beat tally and source-check list

### Requirement: Preview without sending
`email --dry-run --html-out FILE` SHALL write the HTML to FILE, send nothing, and write nothing to
the sheet.

#### Scenario: Preview
- **WHEN** the user runs `email --dry-run --html-out report.html`
- **THEN** `report.html` is written
- **AND** no email is sent and no sheet row changes

#### Scenario: Option without dry run
- **WHEN** `--html-out` is passed without `--dry-run`
- **THEN** the command stops with a clear error

## ADDED Requirements

### Requirement: Rank a US universe by liquidity and momentum
The `watchlist` command SHALL score every stock in the chosen universe, drop stocks below the
liquidity floor, and rank the rest by trailing momentum, highest first.

#### Scenario: Default run
- **WHEN** the user runs `python -m us_invest watchlist`
- **THEN** the S&P 500 universe is scored with a 90-day lookback and a $100M liquidity floor
- **AND** the top 10 liquid stocks by momentum are shown

#### Scenario: Nasdaq-100 universe
- **WHEN** the user passes `--universe nasdaq100`
- **THEN** the Nasdaq-100 constituents are scored instead

#### Scenario: Below the liquidity floor
- **WHEN** a stock's average daily traded value is below the floor
- **THEN** it is excluded from the ranking
- **AND** still appears in the CSV marked as not liquid

#### Scenario: Not enough history
- **WHEN** a stock has fewer price rows than the lookback needs, or no volume
- **THEN** it is skipped and never ranked with partial data

### Requirement: Each ranked row shows the numbers behind the rank
Each ranked row SHALL show last price, average daily traded value, momentum over the lookback,
6-month return, annualized volatility, and distance from the 200-day average. A missing value
SHALL read "data missing".

#### Scenario: Missing 6-month data
- **WHEN** a stock has too little history for the 6-month return
- **THEN** that cell reads "data missing" and the rank still uses the lookback momentum

### Requirement: Mark stocks that do not fit the budget
The command SHALL mark a stock when its share price is above the monthly budget, so a buy
could not meet the minimum order with fractional shares.

#### Scenario: Price above budget
- **WHEN** a stock's price is above the budget set in the sheet or local config
- **THEN** the row is marked "price above budget"

### Requirement: Universe fetch failure does not stop the run
If the constituent list cannot be fetched, the command SHALL use a built-in fallback list and
say so in its output.

#### Scenario: Source unreachable
- **WHEN** the constituent source cannot be read
- **THEN** a fallback list of large liquid stocks is used
- **AND** the output states that the fallback was used

### Requirement: Output goes to the terminal, a CSV and the sheet
The command SHALL print the table, write the full ranked list to a CSV (`watchlist.csv` in the data folder), and, when a sheet is
configured, replace the `Watchlist` tab with the ranked list and the run date.

#### Scenario: Sheet configured
- **WHEN** `GOOGLE_SHEET_ID` and credentials are set and the run is not a dry run
- **THEN** the `Watchlist` tab is replaced with the new ranking

#### Scenario: Dry run
- **WHEN** the user passes `--dry-run`
- **THEN** the table is printed and no CSV or sheet is written

#### Scenario: Sheet write fails
- **WHEN** writing the `Watchlist` tab fails
- **THEN** the command exits with a clear error
- **AND** the CSV is still written

### Requirement: The command never changes portfolio data or trades
The command SHALL NOT write to `Targets`, `Holdings`, `Settings`, or any local holdings file,
and SHALL NOT place orders.

#### Scenario: After a run
- **WHEN** the command finishes
- **THEN** only the `Watchlist` tab and the CSV have changed

### Requirement: Output is not advice
The output SHALL state that momentum looks backward and the list is for review, not a
recommendation.

#### Scenario: Footer
- **WHEN** the table is printed
- **THEN** a reminder line is included

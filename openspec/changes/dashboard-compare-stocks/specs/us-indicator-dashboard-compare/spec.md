# Spec Delta

## Purpose
Let the user compare a few tracked stocks on one chart, using the history already stored, so differences between stocks are visible without switching back and forth.

## ADDED Requirements

### Requirement: Choose stocks to compare
The dashboard SHALL offer a Compare view where the user picks between 2 and 3 stocks from the symbols that have stored history.

#### Scenario: Valid selection
- **WHEN** the user picks 2 or 3 stocks
- **THEN** the dashboard shows one chart with one line per stock

#### Scenario: Too few stocks
- **WHEN** fewer than 2 stocks are picked
- **THEN** the dashboard asks the user to pick at least 2 and shows no chart

#### Scenario: Too many stocks
- **WHEN** the user tries to pick more than 3 stocks
- **THEN** the dashboard does not allow it and says the limit is 3

### Requirement: Choose what to compare
The Compare view SHALL let the user pick one measure: RSI 14, volume ratio, 60-day drawdown, or 20-day volatility. All selected stocks SHALL use the same measure on the same chart. Values SHALL be shown as stored, without rescaling.

#### Scenario: RSI comparison
- **WHEN** the user picks RSI 14
- **THEN** the chart uses the fixed 0 to 100 scale with the 30 and 70 reference lines
- **AND** each stock's stored values are shown on their own dates

#### Scenario: Price is not offered
- **WHEN** the user opens the measure list
- **THEN** price is not in the list

### Requirement: Same chart rules as single-stock charts
Compare charts SHALL follow the same date-axis, missing-value and no-data rules as the single-stock charts: the date axis covers only dates with stored values, missing values are gaps and are never filled or drawn as zero, and a short message replaces a chart with no data.

#### Scenario: Stock with a shorter history
- **WHEN** one selected stock has only 25 days of rows and the others have 60
- **THEN** its line covers only its own dates
- **AND** the other lines still cover their full period

#### Scenario: A stock has no value for the measure
- **WHEN** a selected stock has no stored value for the chosen measure
- **THEN** that stock is left off the chart
- **AND** the dashboard names the stock that has no data

### Requirement: Compare stays read-only
The Compare view SHALL only read stored rows and SHALL NOT write to the database or show connection details. Database errors SHALL show only the existing short safe messages.

#### Scenario: Database error
- **WHEN** reading a selected stock fails
- **THEN** a short safe error message is shown and no connection details appear

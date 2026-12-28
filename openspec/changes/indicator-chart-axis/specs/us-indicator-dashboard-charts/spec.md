# Spec Delta

## Purpose
Define how the indicator history charts choose their axes and show sparse data, so a chart shows only the period that has stored data and stays readable.

## ADDED Requirements

### Requirement: Date axis matches the stored data
Each chart SHALL show a date axis that starts at the earliest stored date and ends at the latest stored date of the selected symbol that has a value for that chart. It SHALL NOT show dates outside that period.

#### Scenario: Full history
- **WHEN** a symbol has stored rows from 2 October to 24 December
- **THEN** every chart's date axis starts on 2 October and ends on 24 December
- **AND** no earlier or later dates appear on the axis

#### Scenario: Indicator starts later
- **WHEN** an indicator has values only from 15 December onward (for example the 200-day average on a new symbol)
- **THEN** that chart's axis covers only the dates that have a value for the plotted series

### Requirement: RSI uses a fixed scale
The RSI chart SHALL use a vertical axis from 0 to 100 and SHALL mark the 30 and 70 levels.

#### Scenario: RSI chart
- **WHEN** the RSI chart is shown
- **THEN** the vertical axis runs from 0 to 100 with clear, non-repeating labels
- **AND** reference lines are drawn at 30 and 70

### Requirement: Sparse values stay visible
A chart SHALL mark each stored value with a point, so a series with one or a few values is visible. Missing values SHALL stay gaps and SHALL NOT be filled in or drawn as zero. Lines SHALL break at stored dates with a missing value for that series. Dates absent from the stored rows, such as weekends, SHALL NOT create breaks.

#### Scenario: Only the latest row has a value
- **WHEN** forward P/E is stored only on the latest date
- **THEN** that one value is visible on the chart

#### Scenario: Gaps in a series
- **WHEN** a series has missing values between two dates
- **THEN** the line breaks at those dates
- **AND** no value is invented for the missing dates

### Requirement: No data message
A chart SHALL show a short message instead of an empty chart when none of its series has a stored value.

#### Scenario: Nothing to plot
- **WHEN** every value for a chart is missing
- **THEN** the dashboard shows a "no stored data" message for that chart

### Requirement: Charts stay read-only
Charts SHALL only use rows already read for the table, and SHALL NOT write to the database or show connection details.

#### Scenario: Chart rendering
- **WHEN** the charts render
- **THEN** no extra database query is made

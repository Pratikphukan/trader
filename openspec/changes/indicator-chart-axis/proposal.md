## Why

The dashboard charts show dates with no data. The date axis starts weeks before the first stored row and ends weeks after the last one (for example, data from October to December is drawn on an axis from mid-August to mid-March). The RSI axis labels also look wrong. This makes the charts harder to read and looks like missing data.

Cause: `st.line_chart` picks and rounds the axis range on its own, and the code gives it no range.

## What Changes

- Draw the dashboard charts so the date axis covers exactly the first and last stored date of the selected stock.
- Show RSI on a fixed 0 to 100 axis with reference lines at 30 and 70.
- Make single or isolated values (forward P/E, target price) visible with point markers, so they do not look like an empty chart.
- Keep the table, the data queries, and the read-only behaviour unchanged.

## Capabilities

### New Capabilities
- `us-indicator-dashboard-charts`: how the dashboard charts choose their axis ranges and show sparse data.

### Modified Capabilities
<!-- None. The charts were added in codex/indicator-history-charts and have no spec in openspec/specs yet. -->

## Impact

- `us_invest/dashboard.py`: replace the chart helper only.
- No new dependency. Altair already ships with Streamlit.
- Tests for the data preparation of the chart (the date range and the sparse data case).
- Depends on the `codex/indicator-history-charts` branch (the charts do not exist in `main` yet). Merge that first.

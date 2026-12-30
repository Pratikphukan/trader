## Why

The dashboard shows one stock at a time. To compare two or three stocks (for example, which one is more overbought), you have to switch the stock selector back and forth and compare in your head.

## What Changes

- Add a **Compare** tab to the dashboard, next to **Charts** and **Data table**.
- Let the user pick 2 or 3 stocks and one measure, then show them as lines on a single chart.
- Measures: RSI 14, volume ratio, 60-day drawdown, and 20-day volatility. These are already comparable across stocks, so no rescaling is needed. Price is not included.
- Reuse the existing stored data, the chart style and the date-axis rules. No new database tables or queries beyond reading the chosen symbols.
- The dashboard stays read-only.

## Capabilities

### New Capabilities
- `us-indicator-dashboard-compare`: choose a few symbols and one measure and compare them on one chart.

### Modified Capabilities
<!-- None. The existing chart rules live in the us-indicator-dashboard-charts change, which is merged but not yet archived, so the compare rules are written as a separate capability. -->

## Impact

- `us_invest/dashboard.py`: add the Compare tab and a function that merges the chosen symbols into one table.
- Reads up to 3 symbols' rows (at most 60 each) with the existing `load_history`.
- Tests for merging and the selection limits.
- No new dependency. No change to the daily workflows.

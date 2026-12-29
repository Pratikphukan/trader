## 1. Compare data preparation

- [ ] 1.1 Add a function in `us_invest/dashboard.py` that takes per-stock frames and one measure and returns one wide table with a `Date` column and one column per stock (outer merge on date); verify with tests: two stocks with the same dates, two stocks with different dates, and a stock with no value for the measure (left out and reported)
- [ ] 1.2 Verify that the merged table works with the existing `_chart_data` (series named by symbol, gaps break the line, no value is filled with zero) and that a stock with a shorter history only covers its own dates

## 2. Compare tab

- [ ] 2.1 Add the "Compare" tab with a multiselect limited to 3 stocks and a measure selector (RSI 14, volume ratio, 60-day drawdown, 20-day volatility; no price); verify that fewer than 2 stocks shows the "pick at least 2" message and no chart
- [ ] 2.2 Draw the chart with the existing chart builder; verify RSI uses the 0 to 100 scale with the 30 and 70 lines and the other measures do not
- [ ] 2.3 Show a short message naming any stock with no data for the chosen measure; verify with a test
- [ ] 2.4 Read each chosen stock with the existing `load_history`; verify a failing read shows only the short safe message and no connection details

## 3. Check

- [ ] 3.1 Check that `st.multiselect` with a selection limit works in Streamlit 1.46 (read the 1.46 source, as was done for `st.dataframe`); note the result in the PR
- [ ] 3.2 Run the full tests; verify the single-stock Charts and Data table tabs are unchanged
- [ ] 3.3 Open the deployed dashboard once; compare ANT (short history) with a full-history stock on RSI and check that each line covers its own dates

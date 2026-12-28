## 1. Chart data preparation

- [x] 1.1 Add a function in `us_invest/dashboard.py` that turns the display frame and a list of columns into a long table (`Date`, `Series`, `Value`) with empty values dropped and dates sorted; verify with tests: normal data, a column missing from the frame, all values empty (returns an empty table), and unparseable dates dropped, and missing observations separating segments without breaking across weekends
- [x] 1.2 Verify a test that the first and last date of the result equal the first and last stored date that has a value, and that a series that starts later does not widen the range

## 2. Chart drawing

- [x] 2.1 Replace `st.line_chart` in `_line_chart` with an Altair line chart: x domain set to the first and last date, no rounding outward, `mark_line(point=True)`, `width="container"`; verify the chart spec built by the helper has the expected x domain
- [x] 2.2 Draw RSI with a y domain of 0 to 100 and rule lines at 30 and 70; verify the chart spec for RSI has that domain and two rules
- [x] 2.3 Keep the "No stored data is available for this chart." message when the prepared table is empty; verify with a test

## 3. Compatibility and check

- [ ] 3.1 Download `streamlit==1.46.0` and check that `st.altair_chart` works with `width="container"` and without Streamlit width arguments; note the result in the PR
- [x] 3.2 Run the full tests; verify the table tab and queries are unchanged
- [ ] 3.3 Open the deployed dashboard once and verify: the date axis matches the data on every chart, RSI shows 0 to 100, and forward P/E shows a dot

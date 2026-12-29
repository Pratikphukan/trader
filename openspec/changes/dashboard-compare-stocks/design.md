## Context

`us_invest/dashboard.py` shows one selected stock. It has `_chart_data` (turns a wide table into long rows with segments for gaps) and `_build_chart` (Altair chart with the date axis fitted to the data and the RSI scale option). `load_history(database_url, symbol)` reads up to 60 rows for one symbol. Each stock has at most 60 rows because the table keeps a rolling window.

## Goals / Non-Goals

**Goals**
- Compare 2 or 3 stocks on one measure in one chart.
- Reuse the existing chart code and rules.

**Non-Goals**
- No more than 3 stocks, no mixing of different measures, no price comparison, no rescaling, no portfolio weighting, no new stored data.
- No change to the single-stock tabs.

## Decisions

1. **A third tab, "Compare".** It sits next to Charts and Data table and has its own stock picker (a multiselect limited to 3). The existing single-stock picker stays as it is.
2. **Merge into one wide table, then reuse `_chart_data`.** For each selected stock, take `Date` plus the chosen measure and rename the measure column to the stock symbol. Outer-merge the stocks on `Date`. Then call the existing `_chart_data(merged, symbols)` so each stock is one series. This keeps the date handling and gap rules in one place.
3. **Chart colours by stock.** The series name is the symbol, so the existing colour legend shows stock names.
4. **Only measures that are already comparable:** RSI 14 (0 to 100), volume ratio, 60-day drawdown (%), 20-day volatility (%). Values are shown as stored. Price is left out because stocks at different price levels cannot share one axis without rescaling, and rescaling is out of scope.
5. **RSI** keeps the 0 to 100 scale and the 30 and 70 lines through the existing `rsi` option of the chart builder. The other measures use the automatic value axis.
6. **Reads.** Call the existing `load_history` once per selected stock (at most 3 short queries). Keep the existing safe error handling.
7. **Gaps from merging.** A stock may lack a row on a date where another has one. Those dates are missing values for that stock, so its line breaks there by the existing rule. Dates before a stock's first row are simply absent, not a break.
8. **Compatibility.** Use only widgets that exist in Streamlit 1.46 (`st.multiselect`, `st.selectbox`, `st.tabs`) and the same `st.altair_chart` call as the current charts.

## Risks / Trade-offs

- **Different measures, different scales.** Drawdown and volatility are percentages, volume ratio is a ratio. Because only one measure is shown at a time, they never share an axis.
- **Reads on every rerun.** Streamlit reruns the script on each widget change, so up to 3 queries run each time. The rows are tiny, so this is acceptable. Caching can come later if needed.
- **Visual check needed.** The page cannot be run in CI, so one manual look after deploy is part of the tasks.

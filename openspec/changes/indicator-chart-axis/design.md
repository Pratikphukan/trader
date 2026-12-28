## Context

`us_invest/dashboard.py` draws charts with `st.line_chart`. That function chooses the axis range itself and rounds it outward to neat tick marks. On 60 days of data it adds weeks of empty space on both sides. It also gives no control over the RSI scale, and a series with only one value (forward P/E, target price) draws nothing because a line needs two points.

## Goals / Non-Goals

**Goals**
- The date axis covers only the stored data.
- RSI on 0 to 100 with 30 and 70 lines.
- Single values are visible.

**Non-Goals**
- No new indicators, no new queries, no change to the table tab.
- No interactive zoom or date filter.

## Decisions

1. **Use Altair through `st.altair_chart`.** Altair already comes with Streamlit, so there is no new dependency. It lets us set the x-axis domain to `[first date, last date]` and turn off the "nice" rounding. `st.line_chart` has no such option.
2. **Prepare the data as a long table** (`Date`, `Series`, `Value`, `Segment`). Assign a new segment after each missing observation in a series, then drop rows with no value. The first and last dates come from the remaining rows. Keep this step in a small function with no Streamlit calls, so it can be tested.
3. **Use `mark_line(point=True)`** so isolated values show as dots. Group lines by series and segment to break them at missing values. Never fill missing values with zero. A date absent from the stored rows does not create a break, so weekends and holidays remain connected.
4. **RSI:** fixed y domain `[0, 100]`, plus two thin rule lines at 30 and 70. This also replaces the garbled-looking labels.
5. **Width:** set the width inside the chart (`width="container"`). Do not pass Streamlit's `use_container_width` or `width` arguments, because those differ between Streamlit versions (`>=1.46,<2` is allowed). This is the same compatibility trap we fixed for `st.dataframe`.
6. **Empty chart:** keep the existing "No stored data is available for this chart." message.

## Risks / Trade-offs

- **Streamlit 1.46 default width for `st.altair_chart`** may differ from newer versions. Mitigation: verify with the lowest allowed version's source (as we did for `st.dataframe`), and rely on `width="container"`.
- **Column name drift:** charts use the display names (`Close ($)`, `RSI 14`, ...). A rename would silently drop a series. Mitigation: the data-preparation function ignores unknown columns and a test covers the known names.
- **Cannot run the page in CI.** Visual checking is done once by hand in the browser after deploy.

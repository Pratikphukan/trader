# Tasks

## 1. Building blocks

- [x] 1.1 Create `us_invest/email_html.py` with `esc`, tone colours, `badge`, and `signed` (sign, arrow, tone, "data missing"); verify tests for positive, negative, zero and None values, and that `<`, `>` and `&` are escaped
- [x] 1.2 Add `bar(pct, scale, tone)` as a nested table with high-contrast fills and a `0%` label; verify tests that widths clamp to 0 and 100 percent, None gives no bar, and the output contains no `<img>`
- [x] 1.3 Add the shared weight scale helper; verify a test that two cards use the same scale and that all-zero weights do not divide by zero

## 2. Sections

- [x] 2.1 Add the header band (date, USD value, INR value and rate, prices-as-of); verify tests for all values present and for missing INR or rate
- [x] 2.2 Add `action_box(report)` with the four cases (orders and overweights, no orders, data problem, nothing needs attention) and the plan-error case; verify one test per case, including tone
- [x] 2.3 Add the VIX and 10-year yield chips with arrows; verify tests with a change and with a missing change
- [x] 2.4 Add the flag badges using the existing `_display_flags` text and `_flag_priority` for tone; verify the flag text equals the plain-text email and the "Nothing needs attention." case

## 3. Holding cards

- [x] 3.1 Add `holding_card(row, scale)` using `_metric_cells` for values, with coloured day and week change and the "Now" and "Target" bars; verify tests for a stock, an ETF ("n/a (ETF)"), missing values, and the overweight bar tone above 5 points
- [x] 3.2 Add the earnings surprise summary and plan sections in the new style, plus data quality, holdings date, cache age, history status and the disclaimer; verify a test that every item from the old HTML still appears
- [x] 3.3 Exclude earnings surprises above ±50% from the average, list them as "check source", preserve the beat tally, and test mixed and all-outlier quarters

## 4. Wire-up

- [x] 4.1 Make `render_html` build the page from the new module and keep its signature; run the existing plain-text report checks and verify plain-text and HTML earnings summaries agree
- [x] 4.2 Add `--html-out FILE` to `email --dry-run`, rejecting it without `--dry-run`; verify tests that the file is written, nothing is sent, nothing is written to the sheet, and that using it without `--dry-run` fails clearly
- [x] 4.3 Add UTF-8 metadata and test that full HTML has no external resources, every style is inline, and `<tr>`/`<td>` tags are balanced
- [x] 4.4 Document `--html-out` in `README.md`; verify the command runs as written

## 5. Real-data check

- [ ] 5.1 Run `python -m us_invest email --dry-run --html-out /tmp/report.html` against live data and open it in a browser; verify the header, action line, chips, badges, cards and bars look right at desktop and phone width
- [ ] 5.2 Send one real email and open it in Proton Mail on desktop and on the phone; verify colours, bars and card layout are intact, and nothing is cut off

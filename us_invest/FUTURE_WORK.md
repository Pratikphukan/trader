# US Invest: Future Work

Ideas that are not built yet. Each one should get an OpenSpec change before any code.

## 1. Performance tracking (biggest gap)

**Goal:** the report should say whether your picks work.
Example: "Since start: you +28.2%, SPY +13.8%. In INR: +29.2%."

### The deposit problem

Total value today vs. start is wrong when you add money. A portfolio that goes
from $1,000 to $1,200 may have earned $200, or you may have added $200.

- Log **net deposits** next to the total value each day.
- Gain = value - net deposits.
- Return % = gain / net deposits.
- Start simple. A time-weighted return can come later if needed.

### Sheet tab 1: `Deposits` (you fill this by hand)

| date | amount_usd | usd_inr | note |
|---|---|---|---|
| 2026-11-10 | 500 | 90.80 | first buy |
| 2026-12-01 | 200 | 91.50 | monthly |
| 2026-12-12 | 100 | 92.66 | |

- `usd_inr` is the rate you actually got.
- If blank, the job uses that day's market rate and marks it as an estimate.
- Net deposits = sum of `amount_usd` up to a date.

### Sheet tab 2: `Portfolio_History` (the daily job writes this)

| column | meaning |
|---|---|
| date | report date |
| total_value_usd | sum of shares x price |
| net_deposits_usd | sum of Deposits up to that date |
| gain_usd | total_value_usd - net_deposits_usd |
| return_pct | gain_usd / net_deposits_usd |
| spy_value_usd | value if each deposit had gone into SPY on its date |
| spy_return_pct | SPY version of return_pct |
| usd_inr | rate that day (`INR=X`) |
| value_inr | total_value_usd x usd_inr |
| invested_inr | each deposit x its own rate, summed |
| return_inr_pct | (value_inr - invested_inr) / invested_inr |

### Rules

- One row per date. A second run on the same date replaces that row.
- No row when prices are stale (avoids a fake flat day).
- Never edit by hand. Deleting a bad row is fine; the next run fixes the tail.
- History starts on the day this ships, unless past deposits are backfilled.
- Data comes from Yahoo only: SPY and `INR=X`. No new source.

### Email

One short block from the latest row. Same numbers in the text report.

### Steps

1. Write OpenSpec change `us-portfolio-performance`.
2. Add `Deposits` and `Portfolio_History` to the sheet code (read, write, `sheet init`).
3. Add the performance block to the email and text report, with tests.
4. Optional backfill from past deposits.

### Open question

Do you remember past deposit dates, amounts and rates? If not, start from today.
Option to ship smaller first: skip the INR columns, add them later.

## 2. Record trades in the sheet

- `record` and `deposit` write to a local file today. Holdings are edited by hand.
- Make them write to the sheet, set `holdings_updated_on`, and keep a `Trades` tab
  (price, fee).
- Gives a real cost basis and gain or loss per stock.

## 3. From watchlist to targets

- Compare current `Targets` with the top of the watchlist.
  Example: "MU ranks #1 and you do not track it".
- Suggest only. The user decides what goes into `Targets`.

## 4. Alerts, not only a daily report

- Extra short email only when something important changes: new overweight,
  20% drawdown, earnings tomorrow, data problem.

## 5. Rebalance hints

- Note when a holding is far above target, e.g. "NVDA 19.6% vs 10%: stop adding".
- Needs a written rule first. Suggest only.

## Later

- Dividends and total fees paid ($1 per trade is large on a small portfolio).
- Monthly summary email: performance, trades, watchlist top 10.
- India + US in one INR view (Groww MCP, read-only, on demand, so not in GitHub Actions).
- India tax view (INR gains, remittance totals). Needs a trusted source first.

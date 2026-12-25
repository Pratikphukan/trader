# US Invest: Indicator Plan

Status: plan only. Nothing here is built. Write an OpenSpec change before any code.

## Goal

Keep a 60-day record of a fixed set of indicators for every tracked stock, and show
a short trend per stock in the daily email.

Indicators help find stocks worth a closer look. They are not buy or sell signals.
Use them together, never one alone.

## Two kinds of indicators

| Kind | Can the past be rebuilt? | How we handle it |
|---|---|---|
| Price-based (from daily prices) | Yes. Yahoo gives years of prices. | Compute on the fly. A 60-day backfill works on day one. |
| Snapshot (value of that day only) | No. Yahoo only shows today's value. | Store every day. History starts when we ship. |

## Indicators to track

### Trend and momentum (price-based)

| Indicator | Definition | Reading | Status |
|---|---|---|---|
| SMA 50 | Average close of the last 50 days | Price above = short-term uptrend | In report |
| SMA 200 | Average close of the last 200 days | Price above = long-term uptrend | In report |
| 52-week high / drop from high | Highest close in 252 days, and % below it | Large drop = weak stock | In report |
| RSI (14) | 0-100 momentum score from 14-day gains and losses | Above 70 = run up fast. Below 30 = sold hard. | New |
| MACD (12, 26, 9) | EMA12 - EMA26, with a 9-day signal line | Cross above signal = momentum turning up | New |
| Volume ratio | Today's volume / 20-day average volume | Above 2 = unusual activity | New |

### Risk (price-based)

| Indicator | Definition | Reading | Status |
|---|---|---|---|
| Beta (vs SPY, 1 year) | How much the stock moves compared with SPY | Above 1 = swings more than the market | New |
| Max drawdown (60 days) | Worst fall from a peak inside the window | Shows how rough the ride was | New |
| Volatility (20-day) | Standard deviation of daily returns | Higher = wilder | New |

### Value and business (snapshot, must be stored daily)

| Indicator | Reading | Status |
|---|---|---|
| Forward P/E | High vs its own history = expensive | In report (`PE_History`) |
| Analyst target price and upside % | Where analysts think the price goes | In report |
| Earnings surprise | Beat or miss vs expectation | In report |
| Revenue growth, profit margin | Business health | In report |

## Rules for new stocks (for example ANT)

- A new listing has too little history. SMA 200, beta and some others stay empty.
- Show "not enough history", never a fake number.
- Do not flag a weekly jump in the first few weeks after listing.
- Do not compute P/E for companies with negative earnings. Show "no profit" instead.

## Storage (60-day record)

- One row per date and symbol, long format, so a new stock needs no new column.
- Columns: `date, symbol, close, sma50, sma200, rsi14, macd, macd_signal, volume_ratio,
  beta, drawdown_60d, volatility_20d, fwd_pe, target_price`.
- 8 stocks x 60 days is about 480 rows.
- Keep only the latest 60 rows per stock. Older rows are deleted after each successful sync.
- Price-based columns are backfilled for the last 60 days on the first run.

### Storage options (decision pending)

| Option | Fit |
|---|---|
| Google Sheet tab `Indicator_History` | Simplest. Already works. Fine for this size. |
| SQLite file on a private `data` branch | Real SQL, no server. Daily commit by the job. Use a concurrency rule. |
| Hosted Postgres (Neon or Supabase) | Best for dashboards. New account and secret. |

Note: the Vercel account has only a Blob store (`cas-store`, used by another project).
It has no database. Blob is not a good fit for queries.

Code should hide storage behind small functions (`read_history`, `write_history`)
so the choice can change later without touching the report.

## Email

- One short trend line per stock, for example: "NVDA: RSI 54 (was 61 ten days ago), above SMA 200."
- Flags only for clear events: price crosses below SMA 200, RSI above 70 or below 30,
  volume above 2x average.

## Steps

1. OpenSpec change `us-indicator-history`.
2. Indicator functions in `us_invest/indicators.py`, with unit tests on known numbers.
3. Storage layer and `Indicator_History` with the 60-day backfill.
4. Trend lines and flags in the text and HTML email.
5. Check on real data, including a new stock with short history.

## Open decisions

- Storage: Sheet, SQLite branch, or hosted Postgres.
- Decided: keep 60 rows per stock only (rolling window).
- Which indicator flags are worth an email line, and the thresholds.
- Whether RSI and beta ship first as the smallest useful step. Proposed: yes.

# Design

## Approach

Copy the idea of `scripts/build_watchlist.py`, but keep it inside the `us_invest` package so it
reuses the sheet client, config and CLI. The scoring is pure functions, so tests need no network.

```
fetch universe  ->  download prices  ->  score each stock  ->  filter by liquidity
                                                              ->  rank by momentum
                                                              ->  print / CSV / sheet
```

## Universe

- S&P 500 and Nasdaq-100 constituent lists are fetched from a public page and parsed with
  `pandas.read_html`. Class-share symbols such as `BRK.B` become `BRK-B` for Yahoo.
- If the fetch or parse fails, use a built-in list of about 50 large liquid stocks and print
  "fallback list used". This matches what the India script does.
- The universe is a function `fetch_universe(name) -> (symbols, used_fallback)`. Tests pass a
  fake instead of fetching.

## Prices

- One batched `yfinance.download(symbols, period="1y", interval="1d")` call, not 500 separate
  calls. It is faster and less likely to be rate limited. Symbols with no data are skipped.
- One year of history is enough for the 200-day average and the 6-month return.

## Scoring (`score_symbol`)

For one stock's frame of close and volume, over the last `lookback` rows (default 90):

| Metric | Formula |
|---|---|
| Average traded value | mean of close x volume over the lookback |
| Momentum % | last close / first close - 1 |
| 6-month return % | last close / close about 126 rows ago - 1 |
| Volatility % | std of daily returns x sqrt(252) |
| From 200d avg % | last close / mean of last 200 closes - 1 |

Rules:
- Skip when rows are fewer than `max(20, lookback // 2)`, volume sums to 0, or the first close
  is not positive. Never rank on partial data.
- Do not use the last 5 rows differently from the rest. Keep one simple rule, same as India.
- Values that cannot be computed are `None`, shown as "data missing".

## Ranking

1. Mark `liquid = avg_traded_value >= min_traded_value`.
2. Sort liquid stocks by momentum, highest first. Ties break by symbol, so output is stable.
3. Keep the top N for display. The CSV and sheet keep all liquid stocks plus the non-liquid ones
   with a flag, so you can see why a stock was left out.

## Affordability

Mark "price above budget" when last price is above the monthly budget. The budget comes from the
sheet `Settings` when configured, else the local config. This only marks; it never removes a row.

## Sheet tab

- New `Watchlist` tab with columns: `rank`, `symbol`, `last_price`, `avg_traded_value_musd`,
  `momentum_pct`, `return_6m_pct`, `volatility_pct`, `from_200d_pct`, `note`, plus a row or cell
  with the run date and universe name.
- The tab is cleared and rewritten in one update after the whole ranking is built, so a failure
  halfway cannot leave a half-written list. Numbers are written as numbers, not text.
- `sheet init` is unchanged. The tab is created on first `watchlist` run if it is missing.
- The service account already has edit access. No new scope is needed.

## CLI

```
python -m us_invest watchlist [--universe sp500|nasdaq100] [--top 10]
    [--lookback-days 90] [--min-traded-value-musd 100] [--dry-run]
```

`--dry-run` prints only. No CSV, no sheet write.

## Risks and decisions

- **Yahoo is unofficial.** Batch downloads can return partial data. The command reports how many
  symbols were scored out of how many in the universe.
- **Momentum chases winners.** The output says so. It is a list to review, not a signal to buy.
- **Survivorship.** The universe is today's list, so past winners are over-represented. Noted in
  the output footer.
- **No automatic target changes.** You choose which symbols to add to `Targets`. This keeps the
  report and plan from changing without you.
- **Runs on demand, not scheduled.** A monthly GitHub Actions run could come later.

## Assumptions

- $100M daily traded value is a reasonable floor for a large US stock. It is a flag, so you can
  change it.
- The monthly budget in `Settings` is the right limit for "price above budget".
- The universe default is S&P 500. You did not pick one.

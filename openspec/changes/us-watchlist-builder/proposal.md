# Proposal

## Why

For Indian stocks, `scripts/build_watchlist.py` answers "which stocks are worth looking at?"
with a fixed rule: keep liquid names, then rank them by momentum. For US stocks there is no
such tool. Today you pick US symbols by hand, and the daily report only tracks what you
already chose. A repeatable rule gives you a short list of candidates to review each month.

## What Changes

- **New command** `python -m us_invest watchlist` that scores a US stock universe and prints a
  ranked table.
- **Universe:** S&P 500 by default, Nasdaq-100 with a flag. The constituent list is fetched
  from a public source, with a small built-in fallback list if the fetch fails.
- **Liquidity filter:** keep only stocks whose average daily traded value (price x volume)
  is above a floor, default $100 million.
- **Momentum rank:** rank the survivors by trailing return (default 90 days). Show 6-month
  return, volatility, and distance from the 200-day average for context.
- **Affordability note:** mark stocks whose price is too high for your monthly budget to buy
  at the $10 minimum order.
- **Output:** a table in the terminal, a CSV in the `us_invest` data folder, and a new **`Watchlist` tab** in the
  Google Sheet (replaced on each run) when a sheet is configured.
- The command **never changes `Targets` or `Holdings`**. You copy the symbols you want into
  `Targets` yourself.

## Capabilities

### New Capabilities
- `us-watchlist`: ranks a US stock universe by liquidity and momentum and publishes the
  result to the terminal, a CSV and a sheet tab.

### Modified Capabilities

None. The daily report and monthly plan behave as before.

## Impact

- New `us_invest/watchlist.py` (pure scoring and ranking) and a `watchlist` command in
  `us_invest/cli.py`.
- `us_invest/sheet.py`: one new `Watchlist` tab and a write helper. Existing tabs are untouched.
- New tests. No new dependencies (`yfinance`, `pandas`, `gspread` are already used).
- Not in scope: automatic changes to your targets, scheduled runs, emails, or any trading.

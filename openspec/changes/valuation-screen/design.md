# Design

The manual collector reads Yahoo Finance trailing and forward P/E in one
yfinance request per symbol, in the same fixed 50-security batches as the
financial health collector. It stores the latest value and observation date
for each metric. Missing values preserve the corresponding prior value and
date, so each can age out independently. The collector adds the trailing
columns to existing tables on its next run.

The dashboard displays financial-health Pass securities. Trailing P/E drives
the valuation label and forward P/E is a separate supporting comparison.
Each metric uses fresh positive observations and the median of available
issuers in the same GICS sub-industry, falling back to sector when fewer than
five issuers are available. Each CIK counts once per metric. A difference of
at least 20% is labeled below or above the trailing peer median. These are
descriptive screening thresholds. Nonpositive multiples are not meaningful.
Missing, stale or insufficient peer data remains Unknown.

Show the number of fresh positive observations alongside the full number of
distinct issuers in each selected peer group. A median may be based on a
partial sample. Historical valuation is outside the scope of this screen.

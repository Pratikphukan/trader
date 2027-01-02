# Design

The manual collector reads Yahoo Finance forward P/E through yfinance in the
same fixed 50-security batches as the financial health collector. It stores
only the latest observation per symbol, with its UTC date. A missing provider
value preserves the last stored value and its original date so it can age out.

The dashboard compares a fresh positive multiple with the median of available
issuers in the same GICS sub-industry, falling back to sector when fewer than
five issuers are available. Each CIK counts once. A difference of at least
20% is labeled below or above the peer median. These are descriptive screening
thresholds. Nonpositive multiples are not meaningful. Missing, stale or
insufficient peer data remains Unknown.

Show the number of fresh, positive observations alongside the full number of
distinct issuers in the selected peer group. The median may still be based on
a partial sample.

Historical valuation is outside the scope of this screen.

# Design

The manual collector reads Yahoo Finance forward P/E through yfinance in the
same fixed 50-security batches as the financial health collector. It stores
only the latest observation per symbol, with its UTC date. Repeated runs
preserve an existing same-day value when the provider returns no value.

The dashboard compares a fresh positive multiple with the median of available
issuers in the same GICS sub-industry, falling back to sector when fewer than
five issuers are available. Each CIK counts once. A difference of at least
20% is labeled below or above the peer median. These are descriptive screening
thresholds. Nonpositive multiples are not meaningful. Missing, stale or
insufficient peer data remains Unknown.

Historical valuation is outside the scope of this screen.

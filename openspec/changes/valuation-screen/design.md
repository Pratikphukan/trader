# Design

The manual collector reads Yahoo Finance trailing and forward P/E in one
yfinance request per symbol, in the same fixed 50-security batches as the
financial health collector. It stores the latest value and observation date
for each metric. Missing values preserve the corresponding prior value and
date, so each can age out independently. The collector adds the trailing
columns to existing tables on its next run.

The dashboard displays financial-health Pass securities. Trailing P/E drives
the valuation label and forward P/E is a supporting comparison. Both medians
use the same distinct issuers with fresh positive values for both metrics.
Prefer the same GICS sub-industry when at least five paired issuers qualify,
otherwise use the sector. A CIK counts once, using a symbol with both values.
A company must also have both fresh positive values for comparison. A
nonpositive trailing multiple is Not meaningful. Other incomplete comparisons
remain Unknown.

A difference of at least 20% is labeled below or above the trailing peer
median. These are descriptive screening thresholds. Show the shared eligible
issuer count alongside the full distinct issuer count for the selected group.
Historical valuation is outside the scope of this screen.

# Design

Use five consecutive annual USD 10-K/10-K/A periods. Store additional facts
in a JSONB column with tag, accession and filing date. Merge newer facts
independently of industrial cash flow completeness. Existing records remain
available until a manual batch is collected again.

Bank checks use positive net income and book equity/assets. The latter is a
simple balance sheet proxy and does not measure regulatory capital or loan
quality. Insurance checks use net income/year-end book equity. Property and
casualty insurers also use claims/earned premiums, which excludes expenses and
is not a combined ratio. Thresholds are screening heuristics and are not
regulatory requirements.

Asset managers, insurance brokers, exchanges and payment processors use the
existing profitability and cash flow checks. Other financial industries remain
Separate review until dedicated rules are available. Missing required facts
produce Unknown. No automatic collection or trading is added.

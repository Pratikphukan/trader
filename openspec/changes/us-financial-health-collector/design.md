## Context

The existing US dashboard reads `indicator_history`. Financial statements arrive on a different cadence and need fiscal period and filing provenance. The collector uses a versioned S&P 500 constituent snapshot.

## Decisions

1. **Freeze the universe.** Use a versioned, ordered S&P 500 constituent list with ticker, company name, sector and SEC CIK. Document the source and snapshot date, deduplicate tickers and preserve distinct share classes. Store the snapshot identifier with each run so positions cannot silently shift. The final batch may be shorter than 50, and additional batches cover any constituents beyond 500.
2. **Select a batch manually.** A GitHub Actions `workflow_dispatch` input selects 1–50, 51–100, and so on through 451–500. Ranges are inclusive and one based. A final short batch is allowed. Reject empty or invalid ranges before contacting the SEC. No schedule or automatic collection is added.
3. **Read SEC Company Facts.** Map tickers to CIKs using SEC mapping and validate the configured CIK. Fetch one companyfacts response per company where possible. Use reported annual US GAAP facts from 10-K and 10-K/A filings. Select five distinct completed fiscal periods by start and end dates, not filing year alone. Ignore quarterly and year to date durations. Prefer the latest filing for a period, including restatements, and retain accession, filing date, units and source tags. Flag unsupported reporting standards or ambiguous tags for review.
4. **Handle facts conservatively.** Collect revenue, net income, operating cash flow and payments for property, plant and equipment as capital expenditure. Treat negative capex as unknown after selecting the latest filing. Do not infer zero from a missing fact or sum overlapping tags. Compare only compatible currencies and periods. Missing or ambiguous facts remain unknown.
5. **Calculate health.** Free cash flow is operating cash flow minus capex. Pass requires positive net income in 5 of 5 years, positive operating cash flow in at least 4 of 5, positive free cash flow in at least 4 of 5 and positive latest free cash flow. Zero is not positive. Require five complete comparable years with period ends 350 to 380 days apart for a pass or review classification. Otherwise use Unknown. Banks, insurers and other financial companies receive Separate review until sector specific rules exist.
6. **Store annual data separately.** Add `us_company_financials` keyed by CIK and fiscal period end, with ticker mapping, fiscal period, currency, values, provenance and collection timestamp. Upsert idempotently. Revenue is optional for health updates. Process shared CIKs once per batch using the first ticker in the ordered universe as the canonical name. Preserve previously valid observations on failed or incomplete fetches and report the failure. Record restatements with their source. Derive health from stored annual rows so rule changes remain visible.
7. **Respect access and secrets.** Send an identifying SEC User-Agent configured in a GitHub secret, throttle requests below the SEC fair access limit, retry transient errors with bounded backoff and cache responses within a run. Keep database credentials in secrets and redact them from logs. Use a least privilege database role where available.
8. **Show the results.** The Streamlit view reads stored annual data and shows the health status, individual checks, fiscal years and filing links. It does not collect data or place orders.

## Risks and open decisions

- The initial snapshot is frozen in `us_invest/data` with attribution. Refreshing it requires a new version and updated batch choices.
- SEC tags vary by issuer. Unsupported or ambiguous facts must stay unknown until reviewed. Foreign issuers using IFRS and financial companies need separate handling.
- SEC requests can fail or be throttled. Report per company outcomes and allow a failed batch to be rerun without deleting good data.
- The initial health rules are screening heuristics. Valuation, risk and sector comparisons remain separate future work.

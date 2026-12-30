## Why

Researching hundreds of US stocks by hand is difficult. The existing dashboard shows price indicators, but it does not tell us whether a company has consistently earned profits and generated cash.

## What Changes

- Collect five completed fiscal years of reported financials from SEC EDGAR for a selected batch of up to 50 US stocks.
- Run collection only when a person starts the GitHub Actions workflow and chooses a range such as 1–50 or 51–100.
- Calculate transparent financial health checks from net income, operating cash flow and capital expenditure.
- Save annual observations in Supabase and show the checks in a read-only Streamlit view.
- Mark incomplete data as unknown and route financial companies to separate review.

## Capabilities

### New Capabilities

- `us-financial-health-collector`: manual batches, SEC data collection, annual storage and financial health checks.
- `us-financial-health-view`: read-only display of results and the reasons behind them.

### Modified Capabilities

None.

## Impact

- New collector, calculation helpers, database migration, manual workflow and dashboard view.
- Existing daily report and indicator history jobs remain unchanged.
- A reviewed ticker universe and SEC contact user agent must be configured before collection. Groww eligibility must be verified separately.

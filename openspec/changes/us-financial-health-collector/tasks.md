## 1. Universe and collection

- [x] 1.1 Define the versioned S&P 500 constituent snapshot, source date, sectors and CIK mapping
- [x] 1.2 Implement inclusive batch selection and validation for ranges of 50
- [x] 1.3 Implement SEC Company Facts retrieval with contact identification, throttling and bounded retries
- [x] 1.4 Extract five distinct annual periods with units, filing provenance and restatement handling
- [x] 1.5 Add fixtures for missing facts, duplicate filings, restatements and unsupported issuers

## 2. Financial health and storage

- [x] 2.1 Calculate free cash flow and the four health checks
- [x] 2.2 Handle incomplete data and financial companies explicitly
- [x] 2.3 Add the annual financials migration and idempotent writes that preserve valid data
- [x] 2.4 Test calculations, batch boundaries, failed fetches and repeated writes

## 3. Manual workflow and dashboard

- [x] 3.1 Add a workflow_dispatch only job with batch choices and secret configuration
- [x] 3.2 Add a read only Streamlit view with check explanations and filing links
- [x] 3.3 Verify safe errors and that daily report and indicator jobs are unchanged
- [ ] 3.4 Run the test suite and verify one small batch against SEC filings before expanding

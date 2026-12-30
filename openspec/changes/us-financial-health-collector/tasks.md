## 1. Universe and collection

- [ ] 1.1 Define and review the versioned ticker universe, CIK mapping and Groww eligibility fields
- [ ] 1.2 Implement inclusive batch selection and validation for ranges of 50
- [ ] 1.3 Implement SEC Company Facts retrieval with contact identification, throttling and bounded retries
- [ ] 1.4 Extract five distinct annual periods with units, filing provenance and restatement handling
- [ ] 1.5 Add fixtures for missing facts, duplicate filings, restatements and unsupported issuers

## 2. Financial health and storage

- [ ] 2.1 Calculate free cash flow and the four health checks
- [ ] 2.2 Handle incomplete data and financial companies explicitly
- [ ] 2.3 Add the annual financials migration and idempotent writes that preserve valid data
- [ ] 2.4 Test calculations, batch boundaries, failed fetches and repeated writes

## 3. Manual workflow and dashboard

- [ ] 3.1 Add a workflow_dispatch only job with batch choices and secret configuration
- [ ] 3.2 Add a read only Streamlit view with check explanations and filing links
- [ ] 3.3 Verify safe errors and that daily report and indicator jobs are unchanged
- [ ] 3.4 Run the test suite and verify one small batch against SEC filings before expanding

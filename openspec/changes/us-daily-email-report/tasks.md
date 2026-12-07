# Tasks

## 1. Prerequisites

- [x] 1.1 Confirm the `us_invest/` planner, its tests, yfinance dependency, README instructions, and ignored `data/us_invest/` path are present on this branch

## 2. Metrics and report logic

- [x] 2.1 Add price metrics for price, day/week change, 200-day average, 52-week high, and VIX; missing values remain explicit
- [x] 2.2 Add weekly cached business metrics for forward P/E, revenue growth, profit margin, and debt-to-equity
- [x] 2.3 Add pure report rows for portfolio values and target weights, with explicit missing data
- [x] 2.4 Add informational flags for weight drift, 200-day trend, weekly jump, 52-week drawdown, stale holdings, and missing prices
- [x] 2.5 Include the unchanged output of the existing `make_plan`; weekly-jump flags use the same threshold, and eligible buys retain the existing Wait note
- [x] 2.6 Add text/HTML renderers and tests for report content

## 3. CLI and email

- [x] 3.1 Add `check` to print the report
- [x] 3.2 Add Gmail SMTP mailer with clear missing-credential and authentication errors
- [x] 3.3 Add `email --dry-run`; tests confirm no email is sent and holdings files are unchanged
- [x] 3.4 Document local commands, Gmail configuration, and the GitHub secrets

## 4. Scheduled workflow

- [x] 4.1 Add the weekday schedule and manual dispatch workflow
- [x] 4.2 Write portfolio secrets only under runner temp storage; normal email runs do not print portfolio data to logs
- [x] 4.3 Document the five secrets and 60-day inactivity note
- [ ] 4.4 Run actionlint or manually dispatch after the workflow is merged to the default branch; actionlint is not installed in the current environment

## 5. Integration check

- [ ] 5.1 Add the five repository secrets, manually run the workflow, and confirm an email arrives with correct weights and flags

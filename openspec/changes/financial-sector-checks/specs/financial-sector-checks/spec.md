# Financial sector checks

## ADDED Requirements

### Requirement: Industry-specific screening

The dashboard SHALL use the snapshot sub-industry to select a financial
screening profile and explain each check. Banks SHALL require positive net
income and book equity/assets of at least 5% in at least four of five years,
including the latest year. Insurers SHALL require positive net income and
net income/year-end equity of at least 5% in at least four of five years,
including the latest year, with positive equity in all five years.
Property and casualty insurers SHALL additionally require claims/earned
premiums below 100% and at least zero in four of five years and the latest
year. These ratios SHALL be identified as screening proxies.

#### Scenario: Missing data

- **WHEN** a required fact or consecutive fiscal period is missing
- **THEN** the result is Unknown with an explanation

#### Scenario: Other financial industries

- **WHEN** a financial industry has no defined profile
- **THEN** the result is Separate review

### Requirement: Annual source data

The collector SHALL retain SEC filing provenance for additional metrics and
preserve newer stored facts when an older filing is collected.

#### Scenario: Incomplete industrial cash flow

- **WHEN** a financial company has income and balance sheet facts but lacks capex
- **THEN** its available financial facts remain eligible for updates

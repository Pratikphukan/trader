# Valuation screening

## ADDED Requirements

### Requirement: Manual observations

The collector SHALL accept one fixed universe batch and store the latest
dated forward P/E per symbol with source attribution. Provider and database failures SHALL
be logged and fail the run. Missing multiples SHALL remain unavailable.

### Requirement: Relative valuation

The dashboard SHALL show valuation for financial-health Pass securities.
It SHALL use fresh positive observations no older than 14 days, prefer
industry peers with at least five distinct issuers, and fall back to sector
peers. It SHALL show the peer count, median and percentage difference.

#### Scenario: Insufficient data

- **WHEN** a multiple is missing or stale, or fewer than five peers exist
- **THEN** the comparison is Unknown

#### Scenario: Nonpositive multiple

- **WHEN** the latest fresh multiple is zero or negative
- **THEN** the valuation is Not meaningful


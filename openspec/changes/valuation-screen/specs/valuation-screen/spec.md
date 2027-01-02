# Valuation screening

## ADDED Requirements

### Requirement: Manual observations

The collector SHALL accept one fixed universe batch and store the latest
dated trailing and forward P/E per symbol with source attribution. Provider and
database failures SHALL be logged and fail the run. Missing multiples SHALL
remain unavailable.

#### Scenario: Temporary missing value

- **WHEN** a new observation lacks either P/E
- **THEN** the last stored value and original date for that metric are preserved

### Requirement: Relative valuation

The dashboard SHALL show valuation for financial-health Pass securities.
It SHALL use fresh positive observations no older than 14 days, prefer
industry peers with at least five distinct issuers, and fall back to sector
peers independently for trailing and forward P/E. It SHALL show both company
multiples, peer medians, percentage differences, peer counts and full distinct
issuer counts. The valuation label SHALL use trailing P/E with 20% bands.
Forward P/E SHALL be shown as supporting context.

#### Scenario: Insufficient data

- **WHEN** a multiple is missing or stale, or fewer than five peers exist
- **THEN** its comparison is Unknown

#### Scenario: Nonpositive multiple

- **WHEN** the latest fresh trailing multiple is zero or negative
- **THEN** the valuation label is Not meaningful

# Financial health shortlist

## ADDED Requirements

### Requirement: Passing securities

The dashboard SHALL evaluate the latest stored annual records with the
existing financial health rules and display only securities with a Pass
result in the shortlist. It SHALL show the latest fiscal year and checks.

#### Scenario: Incomplete data

- **WHEN** an issuer has no stored records or insufficient required facts
- **THEN** it is counted as Unknown and excluded from the shortlist

#### Scenario: Shared issuers

- **WHEN** multiple securities share a CIK
- **THEN** each passing security is listed and counts are labeled as securities

### Requirement: Read-only filtering

The dashboard SHALL support sector and text filters and sortable columns.
It SHALL read annual records in a bulk query and never collect or modify data.

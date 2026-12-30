# Spec Delta

## Purpose

Make the stored financial health checks understandable in the existing Streamlit dashboard.

## ADDED Requirements

### Requirement: Read only financial health view

The dashboard SHALL display the selected company's stored annual financials, each health check, the overall status and filing provenance. It SHALL use the stored data without triggering SEC collection or database writes.

#### Scenario: View a completed assessment

- **WHEN** a user selects a company with five complete years
- **THEN** the view shows annual net income, operating cash flow, capex and free cash flow
- **AND** it shows the pass or review result and the reason for each check

#### Scenario: Data is incomplete

- **WHEN** the selected company has incomplete financial history
- **THEN** the view shows Unknown and identifies the missing years or fields

#### Scenario: No stored data

- **WHEN** no financial records exist for a selected company
- **THEN** the view explains that a manual collection run is needed

#### Scenario: Financial sector

- **WHEN** the selected company requires sector specific review
- **THEN** the view displays Separate review

#### Scenario: Database error

- **WHEN** the dashboard cannot read the database
- **THEN** it displays a safe error without connection details

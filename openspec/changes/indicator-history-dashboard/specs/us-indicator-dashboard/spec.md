## ADDED Requirements

### Requirement: Browse symbols with indicator history
The dashboard SHALL list symbols that have rows in `indicator_history` and allow the user to select one.

#### Scenario: Symbols exist
- **WHEN** the table contains history rows
- **THEN** the dashboard lists distinct symbols alphabetically
- **AND** selecting a symbol loads that symbol's recent history

#### Scenario: No symbols exist
- **WHEN** the table is empty
- **THEN** the dashboard explains that no indicator history is available

### Requirement: Show sortable indicator history
The dashboard SHALL show the selected symbol's latest 60 stored rows and all stored indicator columns in an interactive table. The user SHALL be able to sort by every column.

#### Scenario: Selected symbol has history
- **WHEN** the user selects a symbol
- **THEN** the dashboard shows its history rows and date
- **AND** each column can be sorted
- **AND** unavailable values remain empty

### Requirement: Keep the dashboard read-only
The dashboard SHALL only read from the database and SHALL not expose database connection details.

#### Scenario: Database is not configured
- **WHEN** `SUPABASE_DB_URL` is missing
- **THEN** the dashboard shows a clear setup message

#### Scenario: Database read fails
- **WHEN** a database read fails
- **THEN** the dashboard shows a short safe error without a URL, host, or password

### Requirement: Keep the hosted dashboard private
A Community Cloud deployment SHALL be configured as a private app. The database URL SHALL be stored in Streamlit's server-side secrets and SHALL NOT be committed to the repository or sent to browser code.

#### Scenario: Hosted app configuration
- **WHEN** the dashboard is deployed to Community Cloud
- **THEN** only authorized app viewers can open it
- **AND** the database URL is read from `st.secrets`


### Requirement: Separate dashboard dependencies from scheduled jobs
The root `requirements.txt` SHALL not include Streamlit. Dashboard setup and test CI SHALL install `requirements-dashboard.txt`, which includes the root requirements and Streamlit. Community Cloud SHALL find a standard `requirements.txt` beside the dashboard entrypoint that includes `requirements-dashboard.txt`.

#### Scenario: Daily jobs install dependencies
- **WHEN** the history-sync or email workflow installs root `requirements.txt`
- **THEN** it does not install Streamlit

#### Scenario: Community Cloud installs dashboard dependencies
- **WHEN** Community Cloud installs dependencies for `us_invest/dashboard.py`
- **THEN** it finds `us_invest/requirements.txt`
- **AND** Streamlit and the project requirements are installed


### Requirement: Document hosted database credential risk
The README SHALL state that the hosted app stores a Supabase owner-role URL, must remain private, and that local use is safer. It SHALL note that a read-only database role is a future improvement.

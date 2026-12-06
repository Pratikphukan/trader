## ADDED Requirements

### Requirement: Groww MCP is used read-only in this repo
The project SHALL include agent guidance stating that the Groww MCP should
only be used for reading data (holdings, positions, charts, market data,
fundamentals) and MUST NOT be used to place, modify or cancel orders. The
guidance is best-effort and does not technically disable write-capable tools.

#### Scenario: User asks the agent to read holdings
- **WHEN** the user asks "what are my investments?"
- **THEN** the agent calls only read tools and reports the result

#### Scenario: User asks the agent to place an order through the MCP
- **WHEN** the user asks the agent to buy or sell through the Groww MCP
- **THEN** the agent refuses to call the order tool
- **AND** points the user to the bot, which enforces the risk limits

### Requirement: Reconcile real holdings against the bot state
The project SHALL provide a script that reads a holdings snapshot JSON file and
a bot state file and prints a report of the differences.

#### Scenario: Position exists only in the real account
- **WHEN** a symbol is in the snapshot but not in the bot state
- **THEN** the report lists it as "not tracked by bot"

#### Scenario: Position exists only in the bot state
- **WHEN** a symbol is in the bot state but not in the snapshot
- **THEN** the report lists it as "missing from account"

#### Scenario: Quantity differs
- **WHEN** a symbol is in both but the quantities differ
- **THEN** the report shows both quantities and the difference

#### Scenario: Everything matches
- **WHEN** both sources hold the same symbols and quantities
- **THEN** the report says they match and the script exits with code 0

### Requirement: Report risk-limit breaches
The reconcile script SHALL compare the snapshot with the `RiskLimits` in
`config/settings.py` and report account-level reference warnings. It SHALL
make clear these are not proof of a bot risk-limit violation because the
snapshot may include positions outside the bot's control.

#### Scenario: Position is too large
- **WHEN** a holding's invested value is above `max_capital_per_position_inr`
- **THEN** the report flags that symbol as an account-level reference warning

#### Scenario: Too many positions
- **WHEN** the number of holdings is above `max_concurrent_positions`
- **THEN** the report flags the count as an account-level reference warning

### Requirement: Reconcile never changes anything
The reconcile script SHALL be read-only. It MUST NOT call the broker API, place
orders, or write to the bot state file.

#### Scenario: Script run
- **WHEN** the script finishes
- **THEN** the state file and the Groww account are unchanged

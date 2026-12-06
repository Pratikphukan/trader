# Proposal

## Why

The Groww MCP server is now connected to Cursor. It can read real holdings and
P&L, but it can also place real orders. Those orders would skip the bot's
hard risk limits in `config/settings.py` (max capital per position, max
concurrent positions, daily loss kill-switch, max daily orders). Note: `STATUS.md`
quotes different numbers than the code today; the code is the source of truth. We want the useful part (read-only portfolio
checks) and none of the risk.

Today there is also no way to compare the real Groww account with what the bot
believes. `trader/persistence.py` says the real account is the source of truth
in live mode, but live reconcile-on-boot is "not yet built".

## What Changes

- Add a project rule that tells the AI agent to use the Groww MCP in
  **read-only mode** in this repo (holdings, positions, charts, market data).
  Order tools (place, modify, cancel) must not be called from chat.
- Add a small script, `scripts/reconcile_holdings.py`, that compares a holdings
  snapshot (JSON copied from the MCP result) with the bot's saved state file
  and the risk limits, then prints the differences.
- Add a short runbook section to `README.md` with the safe prompts and the
  exact steps to run a portfolio check.

No change to the engine, brokers, strategies or risk manager.

## Capabilities

### New Capabilities
- `mcp-readonly-portfolio-check`: rules for using the Groww MCP safely (read-only)
  and a reconcile report that compares real holdings with the bot's state and
  risk limits.

### Modified Capabilities
<!-- None. No existing specs. -->

## Impact

- New: `.cursor/rules/groww-mcp-readonly.mdc`, `scripts/reconcile_holdings.py`,
  `tests/test_reconcile_holdings.py`, README section.
- Reads (does not change): `logs/state_<mode>_<strategy>.json`,
  `config/settings.py` risk limits.
- No new dependencies. The MCP is not called from Python; the snapshot is passed
  as a JSON file.
- Out of scope: US holdings (`us_invest`). The Groww MCP does not cover US stocks.
  Out of scope: letting the bot call the MCP, and live reconcile-on-boot.

# Proposal

## Why

The Groww MCP server can expose real holdings and order tools, but the current
OAuth setup fails issuer validation before sign-in completes. If connected,
orders placed through MCP would bypass the bot's hard risk limits in
`config/settings.py`. The project needs a portfolio reconciliation workflow
and clear best-effort guidance against using MCP order tools. The guidance is
not a technical access control.

Today there is also no way to compare the real Groww account with what the bot
believes. `trader/persistence.py` says the real account is the source of truth
in live mode, but live reconcile-on-boot is "not yet built".

## What Changes

- Add project guidance that tells the AI agent to use Groww MCP only for
  read operations. This is best-effort prompt guidance; it cannot disable
  write-capable tools exposed by the hosted MCP.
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
  README section, and Codex project guidance.
- Reads (does not change): `logs/state_<mode>_<strategy>.json`,
  `config/settings.py` risk limits.
- No new dependencies. The MCP is not called from Python; the snapshot is passed
  as a JSON file.
- Out of scope: US holdings (`us_invest`). The Groww MCP does not cover US stocks.
  Out of scope: letting the bot call the MCP, and live reconcile-on-boot.

# Tasks

## 1. Read-only guard for the Groww MCP

- [x] 1.1 Add `.cursor/rules/groww-mcp-readonly.mdc` (`alwaysApply: true`) and Codex `AGENTS.md` guidance against MCP order tools; both state this is not a technical access control
- [x] 1.2 Add `logs/groww_holdings_snapshot.json` to `.gitignore`

## 2. Reconcile script

- [x] 2.1 Implement INR parsing for plain values, thousands, lakhs, crores, and invalid input errors
- [x] 2.2 Implement snapshot and saved-state loaders for Groww holdings and `broker.positions`
- [x] 2.3 Implement symbol and quantity reconciliation categories
- [x] 2.4 Implement account-level reference warnings for per-position capital and position count
- [x] 2.5 Implement CLI report with optional state input and distinct exit codes for findings and invalid input
- [x] 2.6 Add regression tests for zero-quantity snapshot holdings and malformed bot-state quantities
- [ ] 2.7 Run the reconciliation tests and confirm the state file is not modified

## 3. Docs and integration check

- [x] 3.1 Document the snapshot workflow, command, best-effort MCP boundary, and current OAuth blocker in README
- [x] 3.2 Update README and STATUS risk values to match `config/settings.py`
- [ ] 3.3 End-to-end MCP check after Groww fixes the OAuth issuer metadata; compare output with the app and confirm the agent follows the order-tool rule

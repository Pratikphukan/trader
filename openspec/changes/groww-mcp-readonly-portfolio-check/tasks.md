# Tasks

## 1. Read-only guard for the Groww MCP

- [ ] 1.1 Add `.cursor/rules/groww-mcp-readonly.mdc` (`alwaysApply: true`) that allows only read tools and forbids order place/modify/cancel through the MCP; verify the file exists and names the order tools to avoid
- [ ] 1.2 Add `logs/groww_holdings_snapshot.json` to `.gitignore`; verify with `git check-ignore logs/groww_holdings_snapshot.json`

## 2. Reconcile script

- [ ] 2.1 Create `scripts/reconcile_holdings.py` with `parse_inr` for strings like `"1.78 Thousands"`, `"752.6"`, Lakhs and Crores; verify unit tests for each format and for bad input raising a clear error
- [ ] 2.2 Add `load_snapshot` and `load_bot_positions` (read `PaperBroker.snapshot()` positions from the state file; confirm real key names first); verify tests using a sample snapshot and a sample state file
- [ ] 2.3 Add `compare` (only-in-account, only-in-bot, quantity-differs, match); verify one test per scenario in the spec
- [ ] 2.4 Add `check_limits` against `RiskLimits` (per-position capital, position count), using quantity × average price; verify tests for a breach and for no breach
- [ ] 2.5 Add `main()` with `--snapshot` and `--state` args, a report header noting paper mode usually differs, exit code 0/1; verify `python -m scripts.reconcile_holdings --snapshot <sample>` prints the report
- [ ] 2.6 Add `tests/test_reconcile_holdings.py` including a test that the script does not modify the state file; verify `pytest tests/test_reconcile_holdings.py` passes

## 3. Docs and integration check

- [ ] 3.1 Add a README section "Checking your real portfolio with the Groww MCP" with safe prompts, the snapshot step and the reconcile command; verify the documented commands run as written
- [ ] 3.2 Fix the risk numbers in `STATUS.md` to match `config/settings.py` (or point to the file); verify by comparing the values
- [ ] 3.3 End-to-end check: ask the agent for holdings via the MCP, save the snapshot, run the script, and confirm the report matches the Groww app; also confirm the agent refuses a "buy" request

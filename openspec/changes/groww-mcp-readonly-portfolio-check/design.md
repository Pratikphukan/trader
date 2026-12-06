## Context

- The Groww MCP runs inside Cursor (via `mcp-remote`, OAuth, token lasts about a day).
  Only the AI agent can call it. Python code in this repo cannot.
- The bot has its own Groww API credentials (`trader/groww_auth.py`) and enforces
  limits in `RiskManager` using `RiskLimits` from `config/settings.py`.
- Paper state is saved by `trader/persistence.py` as
  `logs/state_<mode>_<strategy>.json`, with `broker.snapshot()` inside.
- The MCP holdings tool returns values like `"49.26 Thousands"`, so numbers are
  strings and must be parsed.

## Goals / Non-Goals

**Goals**
- Make the MCP safe to leave connected (read-only by rule).
- Give a repeatable way to compare reality with the bot.

**Non-Goals**
- Calling the MCP from the bot.
- Hard technical blocking of order tools (Cursor can't filter individual MCP tools here).
- US holdings, mutual funds, F&O.
- Live reconcile-on-boot.

## Decisions

1. **Rule file, not code, for read-only.** Add `.cursor/rules/groww-mcp-readonly.mdc`
   with `alwaysApply: true`. Reason: the risk is the AI placing orders, and a rule
   is the only control point we have for the MCP. It is a guard, not a lock, and
   the README says so. Alternative considered: remove order tools from the MCP
   config. Not possible with the hosted server.

2. **Snapshot file as the bridge.** The agent calls
   `get_equity_portfolio_holdings` and saves the result to
   `logs/groww_holdings_snapshot.json`. `.gitignore` only ignores `logs/*.log`,
   `*.jsonl` and `*.csv`, so we add this file to `.gitignore` (it holds real
   account data). The script reads that file. Reason: keeps Python free of MCP
   and OAuth.

3. **Parse the MCP number strings in one helper.** `"1.78 Thousands"`, `"752.6"`,
   possibly "Lakhs"/"Crores". Prefer `quantity * average_price` for invested value
   when both are present, so the check does not depend on rounded strings. Fall
   back to parsing the string only if they are missing.

4. **Script layout.** `scripts/reconcile_holdings.py` with pure functions
   (`parse_inr`, `load_snapshot`, `load_bot_positions`, `compare`, `check_limits`)
   and a thin `main()`. Pure functions make unit tests easy and need no network.
   Exit code 0 = match and no breach, 1 = any difference or breach.

5. **Bot positions come from the state file.** Read `broker.snapshot()["positions"]`
   shape from `PaperBroker.snapshot()`. Confirm the exact keys while implementing.
   If no state file exists, report only snapshot-side checks.

## Risks / Trade-offs

- A rule can be ignored or overridden by a direct user request. Mitigation: the rule
  tells the agent to refuse and explain; README states the limit.
- Paper state vs real account will almost always differ in paper mode. The report
  should say so in its header rather than look like an error. Most useful in live mode.
- MCP output format may change. Mitigation: the parser fails loudly with a clear
  message instead of guessing.
- `STATUS.md` quotes risk numbers that differ from `config/settings.py`. We read the
  code values. Fixing the doc is a separate small task (included below).

## Open Questions

- None that change the build. Decided: cash balance is not compared, because the MCP
  holdings tool does not return cash.

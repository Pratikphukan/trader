## Context

- The Groww MCP is configured through Cursor (via `mcp-remote`), but the
  current OAuth attempt fails issuer validation: discovery expects
  `https://api.groww.in/` while metadata reports `https://groww.in`.
  Python code in this repo does not call the MCP.
- The bot has its own Groww API credentials (`trader/groww_auth.py`) and enforces
  limits in `RiskManager` using `RiskLimits` from `config/settings.py`.
- Paper state is saved by `trader/persistence.py` as
  `logs/state_<mode>_<strategy>.json`, with `broker.snapshot()` inside.
- The MCP holdings tool returns values like `"49.26 Thousands"`, so numbers are
  strings and must be parsed.

## Goals / Non-Goals

**Goals**
- Add best-effort guidance for read-only use of the MCP. This is not a hard
  security boundary because write-capable tools remain exposed by the server.
- Give a repeatable way to compare reality with the bot.

**Non-Goals**
- Calling the MCP from the bot.
- Hard technical blocking of order tools (Cursor can't filter individual MCP tools here).
- US holdings, mutual funds, F&O.
- Live reconcile-on-boot.

## Decisions

1. **Agent guidance, not an access control.** Add
   `.cursor/rules/groww-mcp-readonly.mdc` and `AGENTS.md`. These guide the
   agent but do not disable write-capable tools. A real restriction requires
   connecting through a read-only tool allowlist or proxy.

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
   and a thin `main()`. It needs no network. Exit code 0 means no differences
   or account-level reference warnings; 1 means differences/warnings; 2 means
   invalid input.
5. **Account limits are informational.** Compare the full Groww account with
   the bot's per-position and position-count settings only as a reference.
   Other holdings may not be controlled by this bot, so a warning is not proof
   of a bot risk-limit violation.

6. **Bot positions come from the state file.** Read
   `broker.snapshot()["positions"]` from `PaperBroker.snapshot()`. If no state
   file exists, report only snapshot-side checks.

## Risks / Trade-offs

- Agent guidance can be ignored or overridden, and the server may expose
  write-capable tools. A read-only allowlist or proxy is required for a hard
  restriction.
- Groww OAuth issuer metadata currently prevents sign-in. The local snapshot
  workflow can be implemented independently, but an end-to-end MCP check is
  blocked until that metadata issue is resolved.
- Paper state vs real account will almost always differ in paper mode. The report
  labels its state mode and explains that account-level risk checks are references.
- MCP output format may change. Mitigation: the parser fails loudly with a clear
  message instead of guessing.
- README and STATUS risk values can drift from `config/settings.py`; the
  configuration file remains the source of truth.

## Open Questions

- None that change the build. Decided: cash balance is not compared, because the MCP
  holdings tool does not return cash.

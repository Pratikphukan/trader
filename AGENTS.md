# Project agent guidance

## Groww MCP

Use Groww MCP tools only to read holdings, positions, charts, and market data in this repository. Never call a tool that places, modifies, or cancels an order, including similarly named variants. If the user asks for an order through MCP, explain that this repo's integration is for read-only analysis and do not call the order tool.

This instruction is a prompt-level guard only. It does not remove write-capable tools from the MCP server or technically prevent their use. Do not describe the connection as technically read-only. If a hard restriction is required, connect through a read-only tool allowlist or proxy first.

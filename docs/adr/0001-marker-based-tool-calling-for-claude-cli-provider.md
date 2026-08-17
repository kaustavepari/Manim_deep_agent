---
status: accepted
---

# Marker-based tool-calling for the claude_cli provider, not MCP

`claude -p` (headless mode, `app/claude_cli_llm.py`) has no flag for arbitrary custom tool
schemas, so `ClaudeCliChatModel` fakes tool-calling by injecting the tool JSON schemas into
the prompt and parsing a `###TOOL_CALLS###`-delimited JSON block back out — rather than using
`claude -p --mcp-config`, which would give the underlying model real, native tool-calling.

We picked the marker approach because MCP would hand tool-execution *decisions* to Claude
Code's own internal session loop instead of our LangGraph graph, and three things we rely on
are LangGraph-owned: the `delete_scene` human-approval pause (`interrupt_on` +
`InMemorySaver` checkpointer), the `declare_plan` → N-parallel-`task()` fan-out convention,
and the live per-step trace `/chat/{job_id}` polls (built from LangGraph's own message
stream). Moving to MCP would mean losing all three or rebuilding them as bespoke MCP-server
concerns (e.g. a blocking wait inside a tool handler to replicate the approval pause) — a much
larger change than the problem it solves.

## Known cost of this choice

The underlying model sometimes attempts a real native tool call first (a no-op, since
`--tools ""` disables Claude Code's own built-in tools) before self-correcting into the marker
format — a trained instinct an in-prompt instruction dampens but can't fully suppress. This is
non-fatal: `_parse_tool_calls` extracts the marker block wherever it lands in the text, so a
self-corrected turn still executes correctly. It costs one wasted turn's latency, not a lost
generation.

## Revisit if

The marker approach starts actually losing generations outright (unparseable, no
self-correction) rather than just recovering from the occasional wasted turn.

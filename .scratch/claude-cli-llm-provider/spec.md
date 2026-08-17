# Configurable Claude Code CLI Provider

Status: ready-for-agent

## Problem Statement

Every LLM access point in this app routes through exactly one provider —
OpenCode Zen, via `zen_llm.py`'s `ChatOpenAI` wrapper — chosen originally
because it doesn't require an Anthropic API key. For an interview demo, the
user wants the option to generate scenes with Claude instead, since it's the
strongest model available to them, but they only have a Claude Code
subscription (via CLI login), not a raw Anthropic API key. There is
currently no way to route generation through that subscription at all.

Separately, the free-tier OpenCode Zen model has already shown real,
observed flakiness in this app — a scene generation call hung in-flight for
13+ minutes earlier in this project with no way to cancel it, only resolved
by restarting the backend (see the `pythagoras_geometric_proof` incident).
Any subprocess-based provider needs to not repeat that failure mode: calls
must have a bounded timeout and guaranteed process cleanup, not an unbounded
hang that only a full server restart can clear.

## Solution

Add a second, configurable LLM provider that shells out to the actual
`claude` CLI in non-interactive/headless mode (`claude -p`), authenticated
via the user's existing Claude Code subscription login — not by spoofing
headers to impersonate the CLI against the raw API (considered and
explicitly rejected: unlike the OpenCode Zen header workaround, which
patches an inconsistently-enforced rate limiter on a direct-API path the
account is already entitled to, spoofing Claude Code's own client identity
to draw on subscription auth outside the CLI would be circumventing the
actual product/auth boundary between the Claude Code subscription and the
metered API — a different, unacceptable category of workaround).

Selection is a single env var, `LLM_PROVIDER` (`zen` default / `claude_cli`),
read once at the existing `agents.py::build_agent()` provider boundary — the
same seam the prior parallel-scene-generation spec already committed to
keeping provider-agnostic. Nothing above that boundary (scene generation,
the chat orchestrator, the `scene_builder` sub-agent) needs to know or care
which provider is active.

The chat orchestrator needs real tool-calling (`declare_plan`, `create_scene`,
parallel `task()` dispatch per scene, `delete_scene` behind a human-approval
pause) — but `claude -p`'s headless surface has no flag to hand it arbitrary
custom tool schemas the way native function-calling APIs do; its `--tools`
flag only toggles Claude Code's own built-in tools (Read/Write/Bash/...).
The chosen fix is manual/templated tool-calling: inject the tool JSON
schemas into the prompt, instruct Claude to emit a marker-delimited JSON
array when it wants to call one or more tools, and parse that block back
into LangChain's standard tool-call shape. This keeps LangGraph as the
orchestration engine unchanged — same graph, same checkpointer, same
human-approval pause — because only the model is being swapped, not the
orchestrator. An MCP-based alternative (`claude -p --mcp-config`, which
would hand real native tool-calling to Claude) was considered and rejected:
it would hand orchestration itself to Claude Code's own session loop,
replacing the checkpointer/interrupt-resume flow — a much bigger change for
no benefit here.

Every sub-agent's own generation work happens via its own `claude -p`
subprocess; since parallel `task()` dispatch already runs concurrently
(existing behavior, unchanged by this feature), multiple `claude` processes
will be alive at once during a multi-scene plan. Subprocess lifecycle is
deterministic: each call is bounded by its own timeout, killed on timeout
rather than left to hang, and a server shutdown hook guarantees no `claude`
child process outlives the app.

## User Stories

1. As the developer, I want to select which LLM provider powers the app via a single config toggle, so that switching for a demo doesn't require touching application logic.
2. As the developer, I want the default provider to remain OpenCode Zen with zero behavior change when the toggle is left unset, so that this feature can't regress the app's current working state.
3. As the developer, I want scene generation and edits to route through the real Claude Code CLI using my existing subscription login, so that I can demonstrate the app with the strongest model available to me without needing a separate Anthropic API key.
4. As the developer, I want the chat orchestrator's planning and tool-calling (declare_plan, create_scene, parallel task() dispatch, delete_scene) to keep working correctly when the provider is switched to Claude, so that the whole app — not just code generation — demonstrates well.
5. As the developer, I want the human-approval pause before delete_scene to keep pausing and resuming correctly regardless of which provider produced the tool call, so that the safety behavior isn't provider-dependent.
6. As the developer, I want a single Claude response to be able to declare a plan and dispatch multiple parallel scene sub-agents in one turn (a JSON array of tool calls), so that the existing parallel-generation showcase still demonstrates real concurrency under the new provider, not one scene at a time.
7. As the developer, I want each LLM call under this provider to run as its own subprocess with a bounded timeout, so that a stuck call fails and surfaces an error instead of hanging indefinitely the way the earlier OpenCode incident did.
8. As the developer, I want every subprocess this provider spawns to be tracked and guaranteed killed once its call finishes (success, failure, or timeout) or the server shuts down, so that no orphaned `claude` processes accumulate across a demo session or a server restart.
9. As the developer, I want this integration to authenticate purely through the CLI's own normal login session, so that no header-spoofing or auth-boundary workaround is introduced into the codebase.
10. As the developer, I want the Claude model choice and per-call timeout to be configurable independently of the Zen provider's own model/timeout settings, so that tuning one provider never accidentally affects the other.
11. As the developer, I want a malformed or missing tool-call block in a Claude response to fail open to a plain text answer rather than crash the orchestrator turn, so that an occasional formatting slip degrades gracefully instead of breaking the chat job.
12. As the developer, I want this new provider to reuse this repo's existing subprocess idioms (bounded timeout, captured output, explicit cwd) already established for `manim` rendering, so that the codebase doesn't grow a second, inconsistent way of shelling out to external processes.

## Implementation Decisions

- **New module: `app/claude_cli_llm.py`.** Mirrors `app/zen_llm.py`'s shape (one small module, one factory function) but implements a full `langchain_core.language_models.chat_models.BaseChatModel` subclass, `ClaudeCliChatModel`, rather than reusing an existing LangChain integration — required because `deepagents`' only extension point for the model is a `BaseChatModel` instance (`create_deep_agent(model=...)` and each declarative `SubAgent`'s `model` field both accept `str | BaseChatModel`; when a sub-agent omits `model` it inherits the parent's already-resolved model object unchanged, so `scene_builder` needs no changes to also run on this provider).
- **Provider selection: `LLM_PROVIDER` env var (`zen` default / `claude_cli`), resolved once inside `agents.py::build_agent()`.** This is the same boundary the parallel-scene-generation spec already committed to keeping provider-agnostic (its Implementation Decisions: "All model access continues to route through `agents.py`'s `build_agent()`/`run_agent()`... that constraint stays isolated to the existing provider boundary so a future Claude Code CLI provider swap remains a config change"). This feature is that swap.
- **Model resolution is provider-owned, not shared.** When the active provider is `claude_cli`, any Zen-specific model-name argument passed at a `build_agent()` call site (e.g. the chat orchestrator's existing `"hy3-free"` override, tied to a Zen-specific checkpoint-resume quirk) is ignored; Claude's own model choice comes from its own config instead. Each provider owns its own model/timeout configuration independently.
- **Authentication: the CLI's own existing login session only.** No header spoofing, no attempt to impersonate the Claude Code CLI's client fingerprint against the raw Anthropic API. The subprocess runs the real, already-authenticated `claude` binary exactly as a user would invoke it.
- **Headless invocation shape:** `claude -p`, prompt piped via stdin (not argv, to avoid shell-escaping issues with long generation prompts), `--output-format json` (parsed for its `result`/`is_error`/`api_error_status` fields), `--tools ""` (Claude Code's own built-in Read/Write/Bash/Edit tools disabled on every call, orchestrator included — all tool use, both this app's custom tools and deepagents' own built-ins, goes exclusively through this feature's one marker-parsed protocol; keeps a single uniform tool-calling mechanism and avoids giving the model raw shell/file access to the host beyond what this app already deliberately exposes), `--no-session-persistence` (calls are stateless per subprocess; no session files accumulate), explicit `cwd`.
- **Manual/templated tool-calling protocol.** When the model has been bound with tools (`bind_tools`), the prompt gets a tool-registry block (schemas converted via `langchain_core`'s existing `convert_to_openai_tool` utility — no hand-rolled schema extraction needed) plus an instruction to respond with exactly a `###TOOL_CALLS### [ ... ] ###END_TOOL_CALLS###` marker block containing a JSON **array** when calling one or more tools, and to respond with plain text otherwise. The array shape is required, not incidental — it's what preserves the existing "declare a plan, then dispatch N parallel `task()` calls in the same turn" behavior. The response is parsed back into a standard `AIMessage` with `tool_calls` populated; a missing or malformed block fails open to a plain-text `AIMessage` rather than raising.
- **Full conversation history is re-serialized into the prompt on every call.** Because each call is a fresh, stateless subprocess (no `--resume`), `_generate()` flattens the entire message list (system/human/AI/tool) into a role-labeled transcript each time, including re-serializing prior tool calls in the same marker format so Claude sees a consistent view of its own past picks. This means prompt size (and cost/latency) grows with conversation length — an accepted tradeoff for keeping the LangGraph checkpointer as the single source of session truth instead of splitting session state across two systems.
- **`bind_tools()` returns a bound `Runnable`, does not mutate the model instance.** Required for correctness: parallel `task()` dispatch already runs concurrently via a real thread pool, so a shared mutable "currently bound tools" attribute on the model object would be a race condition.
- **Deterministic subprocess lifecycle.** Every `claude -p` call runs through a small module-level, lock-guarded registry of live subprocess handles: registered right before the call blocks, always deregistered in a `finally` once the process is confirmed dead (either it exited normally or was explicitly killed on timeout). A new server shutdown hook kills every still-registered process, mirroring the existing startup reconciliation hook that already sweeps interrupted scene generation/render state.
- **Errors surface through existing error handling, unchanged.** A CLI failure (`is_error` in the parsed JSON, non-zero exit, or timeout) raises, which already flows correctly into `deep_agent_tools.py`'s existing `create_scene`/`edit_scene` exception handling (catches `Exception`, reports `tool_error` back into scene status) — no new error plumbing needed at that layer.

## Testing Decisions

- The seam for this feature's automated tests is `ClaudeCliChatModel._generate()` (and `bind_tools()`) directly — constructing `BaseMessage` lists and tool lists in-process and asserting on the returned `ChatResult`/`AIMessage`, with the actual subprocess call point stubbed (patching the process-spawn call) rather than invoking a live, authenticated `claude` CLI. This is the first automated test seam introduced for LLM-provider logic in this repo (the existing `app/test_scene_manager_edit_description.py` precedent tests scene-manager logic directly, not through a live LLM call, which this seam follows the spirit of) — chosen over the HTTP seam used by the parallel-scene-generation feature's tests because that seam would require live Claude Code credentials and real quota to run, and would inherit the same class of hang/timeout flakiness already observed with the OpenCode provider.
- Cases to cover at that seam: a response containing a well-formed single tool call parses into one `tool_calls` entry with the right name/args; a response containing a JSON array of multiple tool calls parses into multiple `tool_calls` entries in one `AIMessage` (the critical case preserving parallel `declare_plan` + N `task()` dispatch); a response with no marker block returns a plain-text `AIMessage` with no `tool_calls`; a response with a malformed/unparseable marker block fails open to plain text rather than raising; a stubbed process that exceeds the configured timeout results in the process being killed and an error being raised, and the subprocess registry no longer containing that handle afterward; the registry's kill-all path actually kills every currently-tracked handle when invoked.
- One live, manual (not automated) end-to-end check remains valuable and is documented as a verification step rather than a test: run a multi-scene chat request with `LLM_PROVIDER=claude_cli` actually set against the real CLI, observe multiple `claude` processes alive concurrently via the OS process list, confirm none are orphaned after completion, and exercise the `delete_scene` approve/reject pause once to confirm the checkpointer round-trips correctly with this provider's tool calls.
- Out of scope for testing this round: true concurrency-under-load / wall-clock timing proof (matches the existing project-wide precedent already set by the parallel-scene-generation spec), and anything requiring a live authenticated `claude` CLI to pass in CI.

## Out of Scope

- Header-spoofing or any other technique to draw on the Claude Code subscription's auth outside the CLI itself — rejected as a genuine auth-boundary violation, not a workaround for a bug (see Problem Statement/Solution).
- Routing the chat orchestrator's tool-calling through Claude via MCP (`--mcp-config`) — would replace LangGraph's checkpointer/interrupt-resume flow with Claude Code's own session model; considered and rejected for this round.
- Enabling any of Claude Code's own built-in tools (Read/Write/Bash/Edit/...) for any call this app makes — `--tools ""` stays universal.
- A concurrency cap on how many `claude` subprocesses can run at once — inherits the existing "no cap" decision already made for parallel `task()` dispatch in the parallel-scene-generation feature; not revisited here.
- Streaming output from the CLI (`--output-format stream-json`) — calls use the single-shot `json` output format only; no incremental/streaming consumption of Claude's output is implemented.
- Retrying a malformed tool-call block with error feedback (the way `scene_manager.py`'s generation retry loop feeds validation errors back to the model) — the fail-open-to-plain-text behavior is the extent of this round's handling; a feedback-and-retry loop for parse failures specifically is a possible future refinement, not built now.
- Automated tests requiring a live, authenticated `claude` CLI — covered only by the documented manual verification step.
- Any change to the OpenCode Zen provider itself, or to its default-provider status.

## Further Notes

- This spec was produced from a plan-mode design session in which two background research passes confirmed, against this repo's actually-installed `deepagents` 0.7.6 and the actually-installed `claude` CLI (v2.1.233, native `.exe`, already logged in), the exact extension points and CLI flags this design depends on — see Implementation Decisions for the specific mechanisms confirmed (`BaseChatModel` as the sole model extension point, parent-model inheritance for sub-agents omitting `model`, real thread-pool concurrency for parallel `task()` dispatch, `--tools ""` / `--output-format json` / `--no-session-persistence` / stdin-piped prompts as the relevant CLI flags).
- No `CONTEXT.md` or `docs/adr/` exist in this repo, so no domain glossary or ADRs were available to check terminology or prior decisions against; this spec reuses the terminology already established in the prior `parallel-scene-generation` spec (`scene_builder`, `declare_plan`, `task()`, the `agents.py` provider boundary) rather than inventing new vocabulary.
- The earlier `pythagoras_geometric_proof` stuck-generation incident referenced in the Problem Statement is real, observed behavior from this same project session, not a hypothetical — it's the concrete motivation for this spec's emphasis on bounded timeouts and guaranteed subprocess cleanup rather than an assumption that a second provider is automatically more reliable.

## Comments

# How frontier coding agents generate, structure, and track task/todo lists

Research date: 2026-08-18. Scope: primary sources only (official docs, API references, source-adjacent SDK docs, first-party engineering/blog posts). Secondary sources are used only where explicitly marked, and only when no primary source could be found for that specific claim.

## Summary / TL;DR

- **Claude Agent SDK / Claude Code** has a real, documented tool schema for task tracking. The legacy `TodoWrite` tool takes a flat array of `{ content, status, activeForm }` items with `status` in `pending | in_progress | completed`. It is being replaced by four granular tools — `TaskCreate`, `TaskUpdate`, `TaskGet`, `TaskList` — that operate on individually addressable tasks with `taskId`, `subject`, `description`, `activeForm`, `owner`, `metadata`, `addBlocks`/`addBlockedBy` (dependency links), and a `deleted` status. This is the closest thing among all vendors surveyed to a public, versioned task-list schema. [Source: code.claude.com/docs/en/agent-sdk/todo-tracking](https://code.claude.com/docs/en/agent-sdk/todo-tracking)
- Claude Code's **hierarchy** is not inside the todo list itself — it's a separate mechanism: the `Agent` tool (formerly `Task`) spawns subagents whose messages carry a `parent_tool_use_id` field, letting a client reconstruct a parent→child tree of tool calls. Each subagent can keep (or not keep) its own todo/task list; nothing links a todo item to a specific subagent tree node in the schema. [Source: code.claude.com/docs/en/agent-sdk/subagents](https://code.claude.com/docs/en/agent-sdk/subagents)
- **OpenAI's Assistants API** *does* publish a formal, nested step schema: a `Run` contains ordered `RunStep` objects, each with `id`, `type` (`message_creation` | `tool_calls`), a `status` enum (`in_progress|cancelled|failed|completed|expired`, shared with Run status), and a polymorphic `step_details` field that holds either a `message_creation.message_id` or an array of typed `tool_calls` (`code_interpreter`/`file_search`/`function`). This is the most rigorously specified "step" object of everything surveyed — but the Assistants API is the deprecated predecessor to the Responses API. [Source: platform.openai.com Assistants API run-steps reference](https://developers.openai.com/api/reference/resources/beta/subresources/threads/subresources/runs/subresources/steps/methods/retrieve)
- **OpenAI's Responses API** (the current API) does not expose a persisted "task list" object at all — progress is conveyed purely as a **stream of typed SSE events** (`response.created`, `response.output_item.added`, `response.function_call_arguments.delta`, `response.completed`, etc.), i.e., an event log, not a queryable todo/plan resource. [Source: platform.openai.com/docs/api-reference/responses-streaming](https://platform.openai.com/docs/api-reference/responses-streaming/response/in_progress)
- **Cursor and Devin do not publish a formal task/step JSON schema.** Both describe *behavior* (Cursor's Plan Mode writes an editable Markdown plan file that can be saved to `.cursor/plans/`; Devin generates a "preliminary plan" of milestones shown in a session UI with clickable progress steps) but neither cursor.com/docs nor docs.devin.ai enumerates field names, types, or status enums for how a plan/todo is represented internally. This is stated explicitly below rather than filled in with a guess. [Source: cursor.com/docs/agent/plan-mode](https://cursor.com/docs/agent/plan-mode); [Source: docs.devin.ai/get-started/devin-intro](https://docs.devin.ai/get-started/devin-intro)
- The one universally-repeated design principle across primary sources (Anthropic's "Building Effective Agents," Claude Code's todo docs, Vercel AI SDK's tool-part states) is: **make the plan/step state a first-class, explicitly-typed object in the message/event stream** — not a side effect the UI has to infer — and **show the plan to the user, not just the final answer**, because transparency into intermediate steps is explicitly called a best practice, not an afterthought. [Source: anthropic.com/engineering/building-effective-agents](https://www.anthropic.com/engineering/building-effective-agents)

---

## 1. Data model / schema for representing a task list

### 1.1 Claude Agent SDK / Claude Code — `TodoWrite` (legacy) and Task tools (current)

Primary source: [Todo Lists — code.claude.com/docs/en/agent-sdk/todo-tracking](https://code.claude.com/docs/en/agent-sdk/todo-tracking)

**`TodoWrite` (older mechanism, still available via `CLAUDE_CODE_ENABLE_TODO_TOOLS=1` / `CLAUDE_CODE_ENABLE_TASKS=0`)**

The tool is called with a single input, `todos`, an array of objects. Each item's documented shape is:

```
{ content: string, status: "pending" | "in_progress" | "completed", activeForm: string }
```

- `content` — the imperative-form description of the todo (e.g. "Optimize database queries")
- `activeForm` — the present-continuous form shown while the item is `in_progress` (e.g. "Optimizing database queries") — the docs' own example code branches specifically on `todo.status === "in_progress"` to swap `content` for `activeForm` in the rendered text.
- `status` — one of exactly three values in the docs and examples: `pending`, `in_progress`, `completed`.
- Every call to `TodoWrite` **replaces the entire array** — there is no per-item patch; the docs state "One tool call rewrites the full `todos` array."
- No `id`, `parentId`, `dependencies`, or `timestamps` field is present in the `TodoWrite` schema itself — the docs table explicitly contrasts this with the newer Task tools (see below), and the migration guide notes `TaskCreate` "adds one item" where `TodoWrite` had none of that granularity.

**Task tools (`TaskCreate` / `TaskUpdate` / `TaskGet` / `TaskList`) — the current default**

Per the same doc's migration table:

- `TaskCreate` input: `{ subject, description, activeForm?, metadata? }`. The assigned task **id is not in the input** — it comes back in the matching `tool_result` as `{ task: { id, subject } }`, so a client must read the id from the tool *result*, not the tool *call*.
- `TaskUpdate` input: `{ taskId, status?, subject?, description?, activeForm?, addBlocks?, addBlockedBy?, owner?, metadata? }`.
  - `status` is `"pending" | "in_progress" | "completed"`, and setting `status: "deleted"` is the documented way to remove/decline a task (a fourth status value beyond the three "official" ones).
  - `addBlocks` / `addBlockedBy` are explicit **dependency-graph fields** — this is the one place among all vendors surveyed where a task schema documents inter-task dependencies as first-class fields, not just implicit ordering.
  - `owner` and `metadata` are present for assignment/extensibility, though the docs don't enumerate `metadata`'s shape (treated as an opaque object).
  - `TaskGet` / `TaskList` let the model (and, by extension, a monitoring client) read back individual tasks or the full current list rather than replaying the whole stream.
- The docs explicitly warn that the **raw streamed `tool_use` input is not always the canonical shape**: "Claude Code repairs some close-but-incorrect key names before execution, mapping `id` or `task_id` to `taskId` and `active_form` to `activeForm`, but that repair is not reflected in the stream." This is a documented reliability caveat for anyone building a consumer of this stream.
- **Todo lifecycle** (stated verbatim in the doc): Created → `pending` when Claude identifies a task; Activated → `in_progress` when work starts; Completed → marked `completed` when the task finishes; Removed → deleted via `TaskUpdate` with `status: "deleted"`.
- **Model gating**: on TypeScript Agent SDK ≥0.3.233 / Python ≥0.2.139, `TodoWrite`/`TaskCreate`/`TaskGet`/`TaskUpdate`/`TaskList` are *not* available by default on the newest model family (Opus 4.8, Sonnet 5, Fable 5, Mythos 5, etc.) unless the app opts in via `allowedTools`, the `tools` option, or `CLAUDE_CODE_ENABLE_TODO_TOOLS=1`. This is a load-bearing detail for any integration: the tool calls simply won't appear in the message stream unless explicitly enabled.
- Delivery mechanism: todo/task updates are not a separate "state" endpoint — they arrive as ordinary `tool_use` content blocks inside `assistant`-type SDK messages (`message.type === "assistant"`, `block.type === "tool_use"`, `block.name === "TodoWrite"` / `"TaskCreate"` / `"TaskUpdate"`), so a consumer reconstructs list state by watching the message stream.

Also referenced from the TypeScript reference page: `TodoWriteInput` is exported as part of the Agent SDK's union of tool input types (confirmed via search of [platform.claude.com/docs/en/agent-sdk/typescript](https://platform.claude.com/docs/en/agent-sdk/typescript), which 307-redirects to `code.claude.com/docs/en/agent-sdk/typescript` — both under the same docs property).

### 1.2 OpenAI Assistants API — `Run` and `RunStep` objects

Primary sources: [Assistants API deep dive](https://developers.openai.com/api/docs/assistants/deep-dive) and [Retrieve run step — API reference](https://developers.openai.com/api/reference/resources/beta/subresources/threads/subresources/runs/subresources/steps/methods/retrieve)

The deep-dive page states directly: "Run step statuses have the same meaning as Run statuses. Most of the interesting detail in the Run Step object lives in the `step_details` field," and identifies exactly two step-detail kinds: `message_creation` (an Assistant message was created) and `tool_calls` (a tool was invoked).

The API reference's `RunStep` object schema (fields as documented):

```
{
  id: string,
  object: "thread.run.step",
  created_at: number,
  run_id: string,
  assistant_id: string,
  thread_id: string,
  type: "message_creation" | "tool_calls",
  status: "in_progress" | "cancelled" | "failed" | "completed" | "expired",
  cancelled_at: number | null,
  completed_at: number | null,
  expired_at: number | null,
  failed_at: number | null,
  last_error: { code: "server_error" | "rate_limit_exceeded", message: string } | null,
  metadata: object | null,
  step_details: {
    type: "message_creation" | "tool_calls",
    message_creation: { message_id: string } | null,
    tool_calls: [ { id: string, type: "code_interpreter" | "file_search" | "function", code_interpreter, file_search, function } ] | null
  },
  usage: { prompt_tokens: number, completion_tokens: number, total_tokens: number } | null
}
```

This is the most fully specified "step" object among everything surveyed: explicit timestamps for every terminal state (`cancelled_at`, `completed_at`, `expired_at`, `failed_at`), a typed `last_error`, per-step token `usage`, and a discriminated-union `step_details`. Steps are enumerable per Run via the "List run steps" endpoint, giving a flat, ordered, paginated sequence of steps per run. [Source: List run steps — API reference](https://developers.openai.com/api/reference/resources/beta/subresources/threads/subresources/runs/subresources/steps/methods/list)

Caveat: the Assistants API is OpenAI's older, thread/run-based API surface; it coexists with the newer Responses API described in 1.3 below.

### 1.3 OpenAI Responses API — no persisted task-list object; state lives in streamed events

Primary source: [Streaming events — platform.openai.com/docs/api-reference/responses-streaming](https://platform.openai.com/docs/api-reference/responses-streaming/response/in_progress)

The Responses API does not expose a `RunStep`-like resource. Instead, when a response is created with `stream: true`, the server emits typed server-sent events. Confirmed event names from the reference: `response.created`, `response.in_progress`, `response.completed`, `response.failed`, `response.incomplete`, `response.audio.delta`, plus (per OpenAI's community-facing but officially-linked streaming guide) `response.output_text.delta` and an `error` event. The official reference's URL structure (`.../response/function_call_arguments`) confirms function/tool-call argument deltas are also emitted as discrete event types. There is no documented `status` enum shared across a "todo" concept — status is implicit in *which* event type fires (`created` → `in_progress` → `completed`/`failed`/`incomplete`), i.e., a state machine expressed as an event sequence rather than a mutable object with a `status` field.

**Conclusion for 1.3**: unlike the Assistants API's `RunStep`, the Responses API pushes "step tracking" entirely onto the client: the client must accumulate events into its own model of task/tool-call progress. OpenAI does not publish a first-party "task list" data structure for the Responses API.

### 1.4 Cursor — no published schema; Markdown plan files

Primary sources: [cursor.com/docs/agent/plan-mode](https://cursor.com/docs/agent/plan-mode) and [cursor.com/blog/plan-mode](https://cursor.com/blog/plan-mode)

Cursor's Plan Mode (`Shift+Tab` in the agent input) has the agent research the codebase, ask clarifying questions, and produce a plan that is **stored as an editable Markdown file** ("creates a Markdown file with file paths and code references"; "review and edit the plan through chat or markdown files"). Plans are saved by default in the user's home directory and can be moved into the workspace (`.cursor/plans/`) for "team sharing and documentation" and to "make it easy to resume interrupted work." Users can "add or remove to-dos" directly by editing the Markdown.

**Explicit gap**: neither the Plan Mode doc nor the Plan Mode blog post publishes a JSON schema, field list, or status enum for how an individual plan item (todo) is represented under the hood — the public-facing representation is a human-editable Markdown document, not a documented data model. This is stated explicitly per the task instructions rather than inferred.

### 1.5 Devin (Cognition Labs) — no published schema; plan is a UI concept, not a documented data type

Primary sources: [docs.devin.ai/get-started/devin-intro](https://docs.devin.ai/get-started/devin-intro) and [cognition.com/blog/devin-2](https://cognition.com/blog/devin-2)

The Devin 2.0 announcement states: "Each time you start a session, Devin responds in seconds with relevant files, findings, and a preliminary plan," which the user can "modify... to ensure that Devin's understanding of the task is aligned with what you have in mind, before letting Devin work autonomously." The intro docs mention "You can find Devin's tools in the sidebar or by clicking any progress steps in the session," confirming that progress is represented as clickable "steps" in the session UI.

**Explicit gap**: no field names, types, or status enum for a plan/step object were found on either page. Cognition's docs describe the *interaction model* (conversational UI, editable plan before execution, "embedded IDE" for following along) but do not publish a task-list schema.

### 1.6 CrewAI — `Task` object (framework-level, not a coding agent per se, included as requested)

Primary source: [docs.crewai.com/concepts/tasks](https://docs.crewai.com/concepts/tasks)

CrewAI's `Task` class fields, per the documented attribute table: `description: str`, `expected_output: str`, `name: Optional[str]`, `agent: Optional[BaseAgent]`, `tools: List[BaseTool]`, `context: Optional[List["Task"]]` (other Task objects whose output this task consumes — an explicit dependency mechanism), `async_execution: Optional[bool]`, `human_input: Optional[bool]`, `markdown: Optional[bool]`, `config: Optional[Dict[str, Any]]`, `output_file`/`create_directory`, `output_json`/`output_pydantic` (typed output schemas), `callback: Optional[Any]`, `guardrail`/`guardrails: Optional[Callable]/[List[Callable]]`, `guardrail_max_retries: Optional[int]`. Notably, CrewAI's dependency model is `context: List[Task]` — a task lists the *other tasks* whose outputs feed it, which is a different (object-reference) style of dependency graph than Claude's `addBlocks`/`addBlockedBy` (ID-reference) style.

### 1.7 AutoGPT — no primary-source task schema found

A GitHub search of [github.com/Significant-Gravitas/AutoGPT](https://github.com/significant-gravitas/autogpt) via web search did not surface a specific, citable `Task`/step class definition or schema page within the scope of this research pass (search results only produced high-level descriptions of the plan→act→reflect loop, not a documented data model). No primary-source schema is cited here; none should be inferred.

---

## 2. Hierarchical vs. flat steps

- **Claude Agent SDK**: the todo/task list itself is **flat** — `TodoWrite`'s `todos` array and the Task tools' `TaskCreate`/`TaskUpdate` calls have no `parentId` or nesting field. Hierarchy instead comes from a **separate, orthogonal mechanism**: the `Agent` tool (renamed from `Task` in Claude Code v2.1.63) spawns a subagent as its own isolated conversation; every message emitted from within that subagent's context carries a `parent_tool_use_id` field pointing back to the `Agent` tool-call that spawned it. A client watching the message stream can therefore reconstruct a call tree (main agent → `Agent` tool call → subagent's own messages, potentially containing their *own* nested `Agent` calls) purely from `parent_tool_use_id` chains, even though each level's todo list is independent and not linked into that tree by id. Subagents can nest further, and the SDK provides explicit `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` (default 3) and `CLAUDE_CODE_MAX_CONCURRENT_SUBAGENTS` (default 20) limits to bound that tree's size. [Source: code.claude.com/docs/en/agent-sdk/subagents](https://code.claude.com/docs/en/agent-sdk/subagents)
- For orchestrating **large numbers** of agents/subtasks beyond ad hoc subagent delegation, the SDK also documents a distinct `Workflow` tool that "moves the orchestration into a script the runtime executes outside the conversation context" — implying a scripted, non-conversational hierarchy for very large fan-outs, separate from the turn-by-turn subagent tree. [Source: code.claude.com/docs/en/agent-sdk/subagents](https://code.claude.com/docs/en/agent-sdk/subagents) (links to `/docs/en/workflows`, not independently fetched in this pass)
- **OpenAI Assistants API**: hierarchy is two-level and fixed by the API's own resource model, not a flexible tree — a `Thread` contains `Run`s, and each `Run` contains an ordered, flat list of `RunStep`s; a `RunStep` of type `tool_calls` can itself contain **multiple parallel tool calls** in its `step_details.tool_calls` array, which is the one place nesting occurs (multiple tool invocations grouped under one step), but there is no arbitrary-depth step-of-a-step nesting in the documented schema. [Source: developers.openai.com/api/reference RunStep](https://developers.openai.com/api/reference/resources/beta/subresources/threads/subresources/runs/subresources/steps/methods/retrieve)
- **OpenAI Responses API**: hierarchy is expressed as **event nesting**, not object nesting — `response.output_item.added`/`response.output_item.done` events (confirmed to exist via the reference's URL structure and community streaming guide) wrap individual output items (a message, a function call, a reasoning block), and multiple such items can compose a single response; there is no persisted parent/child step object, only the order in which events arrive.
- **Cursor**: Plan Mode's plan is a single Markdown document with a list of to-dos — the docs describe it as flat ("review and edit the plan... adding or removing to-dos") with no documented sub-plan or nested-task concept.
- **Devin**: the docs mention a plan composed of "milestones," and clickable "progress steps," but do not document whether milestones nest into sub-steps or are a flat list — this is not specified in the reachable pages, and is reported here as a gap rather than assumed to be flat or nested.
- **LangGraph** (included per the requested primary-source list): its state model is built around **checkpoints**, not a task list, but has a directly relevant nesting concept. Per the `StateSnapshot` reference type, a checkpoint returned by `get_state()` is a `NamedTuple` with fields `values`, `next`, `config`, `metadata`, `created_at`, `parent_config`, `tasks`, `interrupts` — `next` names the node(s) to run in the following step, and `tasks` is a tuple of `PregelTask` objects describing the pending tasks for that step; `parent_config` links a checkpoint back to its predecessor, giving a linear-with-branches history rather than a todo tree. Subgraphs (a graph invoked as a node of another graph) are LangGraph's mechanism for hierarchical decomposition, analogous in spirit to Claude's subagents, though this research pass could not fetch LangGraph's subgraph-specific documentation page directly (page repeatedly returned only a redirect placeholder to WebFetch); the `StateSnapshot` field list above is confirmed via [reference.langchain.com/python/langgraph/types/StateSnapshot](https://reference.langchain.com/python/langgraph/types/StateSnapshot).

---

## 3. Real-time progress display

- **Claude Agent SDK**: progress is delivered as an **ordered stream of SDK messages** the host application iterates with `for await (const message of query(...))`. Todo/task changes appear as `tool_use` blocks with `block.name === "TodoWrite"` (carrying the full `todos` array each time) or `"TaskCreate"`/`"TaskUpdate"` (carrying incremental patches); the docs' own reference implementation is literally a `TodoTracker` class that keeps local `todos` state, recomputes `completed`/`in_progress` counts, and reprints the list with ✅/🔧/❌ icons on every update — i.e., the documented pattern *is* "live-streaming checklist," built by the consuming app, not the SDK. [Source: code.claude.com/docs/en/agent-sdk/todo-tracking](https://code.claude.com/docs/en/agent-sdk/todo-tracking)
- **Streaming Input Mode** is the SDK's recommended session mode specifically because it supports "real-time feedback: see responses as they're generated, not just final results," alongside mid-session interruption and message queuing — general infrastructure that a todo-tracking UI rides on top of. [Source: code.claude.com/docs/en/agent-sdk/streaming-vs-single-mode](https://code.claude.com/docs/en/agent-sdk/streaming-vs-single-mode)
- **Claude Code CLI** itself exposes two different "see everything" modes, per the CLI reference and corroborating community reporting of the official flag behavior: `--output-format stream-json` for machine-readable event streaming (confirmed directly from the CLI reference: "`--output-format` — Specify output format for print mode (options: `text`, `json`, `stream-json`)" [Source: code.claude.com/docs/en/cli-reference](https://code.claude.com/docs/en/cli-reference)), and a `--verbose` flag / `/config` → "Verbose output" toggle plus a `Ctrl+O` "transcript view" for interactively inspecting history in the terminal UI. The verbose/transcript-mode behavioral description here is sourced from GitHub issue discussion and third-party write-ups, not confirmed verbatim from the truncated CLI reference fetch in this pass — flagged explicitly as not fully primary-source-verified. [Non-primary corroboration: GitHub anthropics/claude-code issue #14511](https://github.com/anthropics/claude-code/issues/14511)
- **OpenAI Responses API**: real-time progress is the SSE event stream itself — `response.created` → `response.in_progress` → per-item `response.output_item.added`/deltas (e.g. `response.function_call_arguments.delta`) → `response.output_item.done` → `response.completed`/`response.failed`/`response.incomplete`. This is a low-level event log a client renders into any UI it wants (checklist, spinner, log), unlike Claude's higher-level "the tool call payload is already a todo list" approach. [Source: platform.openai.com/docs/api-reference/responses-streaming](https://platform.openai.com/docs/api-reference/responses-streaming/response/in_progress)
- **OpenAI Assistants API**: real-time progress can be polled (retrieve/list run steps) or streamed; the deep-dive doc frames steps as inspectable objects with a `status` that mirrors the parent Run's status, so a UI can show a step as `in_progress`/`completed`/`failed`/etc. directly from the object rather than an event type. [Source: developers.openai.com/api/docs/assistants/deep-dive](https://developers.openai.com/api/docs/assistants/deep-dive)
- **Cursor**: Plan Mode is interactive at the plan-authoring stage ("an interactive editor to modify plans inline") but the docs describe the *authoring* experience, not a live per-tool-call progress feed during execution; no explicit "live checklist during execution" UI mechanic is documented on the pages reached. [Source: cursor.com/docs/agent/plan-mode](https://cursor.com/docs/agent/plan-mode)
- **Devin**: the 2.0 blog post's framing — a web interface showing "the plan, editor, shell, and browser in real time" so users can "watch Devin work, intervene when needed" — establishes that Devin's UI is explicitly multi-pane and live, but (again) without a documented schema behind what's rendered. [Source: cognition.com/blog/devin-2](https://cognition.com/blog/devin-2)
- **Vercel AI SDK** (design-pattern reference, included per the requested source list): the documented pattern for showing tool-call progress in a UI is a `state` field on each streamed tool "part," with three documented values — `input-available` (tool call initiated, awaiting execution), `output-available` (completed with result), `output-error` (failed) — and a UI switch statement that renders a different component per state (e.g., a loading indicator for `input-available`, the result component for `output-available`). This is the clearest first-party "how to render live tool-call progress" pattern found in this research pass. [Source: Vercel AI SDK docs — generative UI / tool call states, ai-sdk.dev/docs/ai-sdk-ui/generative-user-interfaces](https://ai-sdk.dev/docs/ai-sdk-ui/generative-user-interfaces)

---

## 4. Surfacing all steps vs. summarizing (expand/collapse UX)

- **Claude Code CLI** draws an explicit line between a default, presumably-summarized interactive view and two "show everything" modes: `--output-format stream-json` (every JSON message — user turn, assistant response, tool call, tool result, system event — one per line, machine-consumable) and interactive verbose/transcript modes for humans. The framing in the corroborating GitHub issue discussion is that `--verbose` prints the raw event stream live ("every tool call, every MCP request, full argument details") while `Ctrl+O` transcript mode is a separate, non-real-time historical full view. Because the CLI reference fetch in this pass was truncated before reaching `--verbose`'s own description, this specific behavioral characterization is flagged as corroborated by community sources rather than independently confirmed against the primary doc text. [Source (partially verified): code.claude.com/docs/en/cli-reference](https://code.claude.com/docs/en/cli-reference); [community corroboration: GitHub issue #14511](https://github.com/anthropics/claude-code/issues/14511)
- **Claude Agent SDK**: subagent isolation is itself a *collapse* mechanism by design — the docs state a subagent's "intermediate tool calls and results stay inside the subagent; only its final message returns to the parent," specifically so that, e.g., "a `research-assistant` subagent can explore dozens of files without any of that content accumulating in the main conversation. The parent receives a concise summary, not every file the subagent read." A host UI wanting the *full* detail must therefore explicitly resume/inspect the subagent's own transcript (the docs document a `resume` flow keyed by `session_id` + `agentId` for exactly this) rather than expect it in the parent stream. This is a first-party example of "summarized by default, expandable to full detail on demand." [Source: code.claude.com/docs/en/agent-sdk/subagents](https://code.claude.com/docs/en/agent-sdk/subagents)
- **OpenAI Assistants API**: because every `RunStep` is a retrievable, listable, paginated object (`List run steps`), a client can choose to show a summarized status line per Run and let the user drill into the full ordered step list on demand — the API's shape supports (without prescribing a specific UI for) an expand/collapse pattern. [Source: developers.openai.com List run steps](https://developers.openai.com/api/reference/resources/beta/subresources/threads/subresources/runs/subresources/steps/methods/list)
- **Cursor**: no documented distinction between a summarized and full view of agent execution steps was found on the reached docs/blog pages; the plan itself (pre-execution) is the primary artifact users review/edit, and it is inherently the full, editable list rather than a collapsed summary.
- **Devin**: "You can find Devin's tools in the sidebar or by clicking any progress steps in the session" implies a collapsed default list of progress steps with drill-in per step, but the intro doc does not elaborate on what "clicking" reveals (full tool I/O vs. a summary) — reported as an explicit gap. [Source: docs.devin.ai/get-started/devin-intro](https://docs.devin.ai/get-started/devin-intro)

---

## 5. Primary source index

- [code.claude.com/docs/en/agent-sdk/todo-tracking](https://code.claude.com/docs/en/agent-sdk/todo-tracking) — Claude Agent SDK "Todo Lists" doc: full `TodoWrite` schema, Task tools (`TaskCreate`/`TaskUpdate`/`TaskGet`/`TaskList`) schema and migration table, todo lifecycle, model-gating behavior, streamed message-block delivery.
- [code.claude.com/docs/en/agent-sdk/subagents](https://code.claude.com/docs/en/agent-sdk/subagents) (also reachable via `platform.claude.com/docs/en/agent-sdk/typescript`, which 307-redirects here) — Subagents/Task(`Agent`)-tool docs: `AgentDefinition` field table, `parent_tool_use_id`, context-isolation and summarization behavior, resume-by-`agentId` flow, depth/concurrency/spend caps, pointer to the `Workflow` tool for large-scale orchestration.
- [code.claude.com/docs/en/agent-sdk/streaming-vs-single-mode](https://code.claude.com/docs/en/agent-sdk/streaming-vs-single-mode) — Streaming Input Mode vs. Single Message Input: real-time feedback, interruption, message queuing.
- [code.claude.com/docs/en/cli-reference](https://code.claude.com/docs/en/cli-reference) — Claude Code CLI reference; confirmed `--output-format text|json|stream-json`; `--verbose` flag description not reached before content truncation in this fetch.
- [developers.openai.com/api/docs/assistants/deep-dive](https://developers.openai.com/api/docs/assistants/deep-dive) — Assistants API conceptual walkthrough of Run/RunStep, `step_details` (`message_creation` vs `tool_calls`), status semantics shared with Run.
- [developers.openai.com/api/reference/.../steps/methods/retrieve](https://developers.openai.com/api/reference/resources/beta/subresources/threads/subresources/runs/subresources/steps/methods/retrieve) — Full `RunStep` JSON schema (all fields, enums, timestamps, `usage`).
- [developers.openai.com/api/reference/.../steps/methods/list](https://developers.openai.com/api/reference/resources/beta/subresources/threads/subresources/runs/subresources/steps/methods/list) — List/paginate run steps endpoint.
- [platform.openai.com/docs/api-reference/responses-streaming](https://platform.openai.com/docs/api-reference/responses-streaming/response/in_progress) — Responses API streaming events reference: `response.created`, `response.in_progress`, `response.completed`, `response.failed`, `response.incomplete`, `response.audio.delta`, function-call-argument delta events, etc.
- [cursor.com/docs/agent/plan-mode](https://cursor.com/docs/agent/plan-mode) — Cursor Plan Mode docs: Markdown plan file, `.cursor/plans/` storage, inline plan editor, no published schema.
- [cursor.com/blog/plan-mode](https://cursor.com/blog/plan-mode) — "Introducing Plan Mode" blog post: workflow narrative, "Save to workspace," suggested-automatically-for-complex-tasks behavior.
- [docs.devin.ai/get-started/devin-intro](https://docs.devin.ai/get-started/devin-intro) — Devin intro docs: conversational UI, embedded IDE, sidebar/progress-step navigation; no published schema.
- [cognition.com/blog/devin-2](https://cognition.com/blog/devin-2) — "Devin 2.0" announcement: preliminary plan per session, editable before autonomous execution, live multi-pane UI (plan/editor/shell/browser).
- [docs.crewai.com/concepts/tasks](https://docs.crewai.com/concepts/tasks) — CrewAI `Task` class attribute table (`description`, `expected_output`, `context: List[Task]` as dependency mechanism, `guardrail(s)`, output-typing fields, etc.).
- [reference.langchain.com/python/langgraph/types/StateSnapshot](https://reference.langchain.com/python/langgraph/types/StateSnapshot) — LangGraph `StateSnapshot` NamedTuple field list (`values`, `next`, `config`, `metadata`, `created_at`, `parent_config`, `tasks`, `interrupts`) and `PregelTask` reference.
- [www.anthropic.com/engineering/building-effective-agents](https://www.anthropic.com/engineering/building-effective-agents) — Anthropic's agent-design patterns (prompt chaining with programmatic checkpoints, orchestrator-workers with dynamic subtask decomposition, autonomous agents pausing for human feedback at checkpoints) and explicit call to prioritize transparency by showing planning steps.
- [ai-sdk.dev/docs/ai-sdk-ui/generative-user-interfaces](https://ai-sdk.dev/docs/ai-sdk-ui/generative-user-interfaces) — Vercel AI SDK docs on rendering streamed tool-call "parts" with `state: input-available | output-available | output-error` mapped to UI components.

**Sources searched but no citable primary schema found (reported as explicit gaps, not filled in with guesses):**
- AutoGPT (github.com/Significant-Gravitas/AutoGPT) — no specific Task/step class definition located via web search within this pass's scope.
- LangGraph subgraph documentation page — repeatedly returned only a redirect placeholder when fetched directly; the `StateSnapshot` schema above was obtained from the LangChain reference site instead.
- Cursor and Devin internal data schemas — both vendors describe UX/workflow, not a JSON schema, on every page reached.

---

## 6. Best-practice UI/UX design patterns

- **Anthropic, "Building Effective Agents"** (anthropic.com/engineering): recommends starting with the simplest pattern that works, and specifically calls out **prompt chaining** (sequential steps with "programmatic checks... at any intermediate step" — i.e., checkpoints a UI can hang a progress indicator on), **orchestrator-workers** (a central LLM "dynamically breaks down tasks... delegates them... and synthesizes their results," useful when the subtask list "aren't pre-defined" — directly relevant to a UI that must render a task list whose shape isn't known upfront), and full **autonomous agents** that "plan and operate independently, potentially returning to the human for further information or judgement" and "can then pause for human feedback at checkpoints or when encountering blockers." The design principle stated explicitly for agentic systems is to prioritize **transparency**, "explicitly showing the agent's planning steps" to the user — a direct, first-party endorsement of exposing the plan/step list in the UI rather than hiding it behind a spinner. [Source: anthropic.com/engineering/building-effective-agents](https://www.anthropic.com/engineering/building-effective-agents)
- **Vercel AI SDK generative UI docs**: the pattern of giving every streamed tool invocation a typed `state` (`input-available`/`output-available`/`output-error`) that a UI component switches on is a directly reusable primitive for a live checklist: each todo/step can carry the same three-state (or richer) status and the UI renders per-state components (spinner, result, error) uniformly. [Source: ai-sdk.dev/docs/ai-sdk-ui/generative-user-interfaces](https://ai-sdk.dev/docs/ai-sdk-ui/generative-user-interfaces)
- **OpenAI's Assistants API design** models steps as durable, independently-fetchable resources (not just transient events), which is a useful reference points for wanting both a live feed *and* a queryable history — the `RunStep`'s full timestamp set (`cancelled_at`/`completed_at`/`expired_at`/`failed_at`) is a directly reusable idea for a step-tree data model that needs to answer "when did this actually finish/fail" after the fact, not just "what's the current status." [Source: developers.openai.com RunStep reference](https://developers.openai.com/api/reference/resources/beta/subresources/threads/subresources/runs/subresources/steps/methods/retrieve)
- **Claude Code's own reference implementation** of a todo UI (in its docs) is itself a best-practice example worth citing directly: a small `TodoTracker` class that (a) keeps local state built purely from the streamed tool-call blocks, (b) computes `completed`/`in_progress` counts for a progress summary line, and (c) swaps between `content` (planned-form) and `activeForm` (present-continuous form) text depending on status — a concrete, working pattern for a live checklist built entirely client-side against a stream, matching almost exactly what a Node/TypeScript Project Panel would need to implement. [Source: code.claude.com/docs/en/agent-sdk/todo-tracking](https://code.claude.com/docs/en/agent-sdk/todo-tracking)

---

## Actionable patterns for our Project Panel

Given the constraints (Node/TypeScript backend, Claude-based coding agent already in use, small team), the most direct path is to **converge on the Claude Agent SDK's own Task-tool shape** rather than inventing a parallel schema, since the agent we're driving already emits exactly this data on the wire.

### Data model

Model a **todo/step row** with fields drawn directly from what Claude's Task tools already produce, extended with a small number of app-specific fields for the hierarchy and tool-call metadata the SDK does *not* bundle into the todo item itself:

```ts
interface ProjectStep {
  id: string;                 // from TaskCreate's tool_result: { task: { id, subject } }
  title: string;               // maps to "subject" (Task tools) / "content" (legacy TodoWrite)
  activeForm: string;          // present-continuous label shown while in_progress
  status: "pending" | "in_progress" | "completed" | "deleted" | "failed"; // SDK gives first 4; add "failed" for our own error surfacing, since SDK doesn't define one
  parentId: string | null;     // NOT in the SDK schema — derive from parent_tool_use_id
                                // when this step was created inside a subagent/Agent tool call
  blockedBy: string[];         // mirror TaskUpdate's addBlockedBy — dependency edges
  blocks: string[];            // mirror TaskUpdate's addBlocks
  owner?: string;               // mirrors Task tools' "owner" (e.g. which scene/subagent)
  metadata?: Record<string, unknown>; // opaque passthrough, mirrors SDK's "metadata"
  toolCall?: {                  // NOT in TodoWrite/Task schema — our own addition for full-detail view
    toolName: string;
    input: unknown;
    output?: unknown;
    error?: string;
  };
  createdAt: string;            // ISO timestamp — SDK doesn't provide this; own bookkeeping
  updatedAt: string;
  startedAt?: string;
  completedAt?: string;
}
```

Rationale for each deviation from the raw SDK schema:
- `parentId` — the SDK deliberately keeps todos flat and puts hierarchy in `parent_tool_use_id` on the *message*, not the todo. Since our Project Panel needs a step tree per scene-generation run (matching the "hierarchical step tree" requirement), derive `parentId` ourselves by tagging each `TaskCreate`/`TodoWrite` event with the `parent_tool_use_id` of the message that carried it, exactly as Claude Code's own subagent-detection example does (`message.parent_tool_use_id`).
- `status: "failed"` and `toolCall` — the SDK's own status enum (`pending|in_progress|completed`, plus `deleted`) has no failure state and no field for tool input/output; add these to support the "show all steps / full detail" requirement, since raw tool-call error text is what the transcript view actually needs to render.
- Timestamps — not part of the documented `TodoWrite`/`Task*` payloads at all; the Assistants API's fully-timestamped `RunStep` (§1.2/§6) is the model to imitate here since Claude's schema doesn't provide it.

### UI pattern

Three-layer view, directly modeled on what's already validated by primary sources:

1. **Live-streaming checklist** (default view) — a flat, top-level todo list per scene-generation job, built exactly the way Claude's own docs build `TodoTracker`: consume `tool_use` blocks (`TodoWrite`/`TaskCreate`/`TaskUpdate`) off the agent's message stream, keep local state keyed by `id`, render `activeForm` text for the `in_progress` row and `title` for the rest, with a completed/total progress line. This satisfies "Todo list with id/content/status/activeForm-style fields" directly against the real wire format.
2. **Expandable step tree** — group rows by `parentId` (derived from `parent_tool_use_id`) so each subagent invocation (e.g., a per-scene worker) collapses to one row by default — mirroring Claude Code's own summarization behavior ("the parent receives a concise summary, not every file the subagent read") — with a expand affordance that lazily fetches/renders that subagent's own child steps, matching the SDK's documented `resume`-by-`agentId` capability if a full replay is needed.
3. **Full transcript/detail view** — per step, an expandable panel showing `toolCall.input`/`toolCall.output`/`error` and timestamps, functionally equivalent to Claude Code's `--output-format stream-json` / verbose mode, but rendered in-app rather than requiring the CLI. Emit this from the backend as an OpenAI-Responses-style typed SSE/event stream over a WebSocket or SSE endpoint (`step.created`, `step.updated`, `step.completed`, `step.failed`) so the frontend can apply the Vercel-AI-SDK-style `state`-driven rendering (`input-available`/`output-available`/`output-error`) uniformly across step types.

### Concrete backend shape

- Persist `ProjectStep` rows (as above) in whatever store the app already uses, keyed by `(jobId, id)`; treat the Claude Agent SDK message stream as the single source of truth that populates/patches these rows.
- Because the Claude Agent SDK's task-tracking tools are **opt-in on newer models** (`CLAUDE_CODE_ENABLE_TODO_TOOLS=1` / explicit `allowedTools` entry), verify this is set in the agent invocation config — otherwise no `TodoWrite`/`TaskCreate` tool-use blocks will ever appear in the stream and the Project Panel will show nothing. This is a concrete, easy-to-miss configuration requirement directly from §1.1.
- Because raw streamed tool inputs can carry non-canonical key names before Claude Code's own repair step (`id`/`task_id` → `taskId`, `active_form` → `activeForm`), parse defensively (check multiple key spellings) exactly as the SDK's own migration-guide code sample does, rather than assuming the canonical field name is always present.

### Top actionable takeaways (for the final report)

1. Use Claude Agent SDK's Task tools (`TaskCreate`/`TaskUpdate`/`TaskGet`/`TaskList`) as the schema baseline — they already give `id`, `subject`(→title), `status`, `activeForm`, `owner`, `metadata`, and dependency edges (`addBlocks`/`addBlockedBy`), which covers most of the "Todo list with id/content/status/activeForm" ask directly from a documented, real tool schema.
2. Hierarchy is not in that schema — build the step tree from `parent_tool_use_id` on the SDK's streamed messages (Agent/subagent tool calls), the same mechanism Claude Code's own docs use to detect subagent invocation.
3. Explicitly opt in to the task-tracking tools (`CLAUDE_CODE_ENABLE_TODO_TOOLS=1` or `allowedTools`) — on current model families they're off by default, which would otherwise silently break the panel.
4. Model status as an explicit state machine per step (mirroring both Claude's `pending|in_progress|completed|deleted` and OpenAI Assistants API's fuller `in_progress|completed|failed|cancelled|expired`) and add `failed` yourself, since Claude's documented enum has no failure state.
5. Implement the three-tier UI (live checklist → expandable subagent tree → full tool-call transcript) — this directly mirrors validated, real production patterns: Claude Code's own `TodoTracker` reference code for tier 1, Claude Code's subagent summarization + resume-by-id for tier 2, and Claude Code's `--output-format stream-json`/verbose mode plus the Assistants API's fully-detailed `RunStep` object for tier 3.

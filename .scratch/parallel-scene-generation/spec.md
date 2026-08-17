# Parallel Scene Generation (Deep Agent Showcase)

Status: ready-for-agent

## Problem Statement

Today, when a user asks the chat agent for something that really decomposes into several scenes (e.g. "make a 4-part animation explaining Fourier series"), the orchestrator has no way to plan the work and hand pieces off — it can only call `create_scene` once per turn, so multi-scene requests get generated one at a time, sequentially, with no visible plan and no parallelism. This undersells what the system actually is: a deep-agent architecture capable of planning, spawning sub-agents, and executing them concurrently. The user needs the chat agent to actually demonstrate that capability — decomposing a multi-scene request into a declared plan, generating the scenes in parallel, and showing live progress against that plan — because this is the centerpiece example they intend to show their mentor as proof of understanding deep-agent concepts, not just interface polish.

Separately, but noticed in the same area: `edit_scene` silently loses history. Every edit overwrites `status.json`'s `description` field with... nothing new — it just leaves the original creation prompt in place forever, so the description no longer reflects what the scene actually contains after edits.

## Solution

When the orchestrator judges (via its own reasoning, not a keyword trigger) that a request requires two or more *new* scenes, it first declares the plan (scene names, descriptions, and operation types) through a new structured tool, then dispatches one parallel sub-agent per scene using the existing deepagents `task()` mechanism, so LangGraph's `Send` API runs them concurrently. Each sub-agent's only job is to create its one scene, reusing all of `scene_manager`'s existing per-scene generation/render/self-correction logic untouched. The frontend reads the declared plan out of the existing chat job step trace and cross-references it against the existing scene-grid poll to show a coarse, plan-scoped X/N progress readout — no new polling endpoint. Once every declared scene reaches a terminal state, the orchestrator arranges them into play order via the existing `set_sequence` tool; it never triggers the separate, heavier `merge_scenes` action.

A single-scene request is unaffected — it continues to go straight through today's direct `create_scene` call, with no plan machinery involved.

Alongside this, `edit_scene`'s description bug is fixed: edits append to the existing description as a running history instead of leaving it stale.

## User Stories

1. As a user chatting with the agent, I want a single request that clearly implies multiple new scenes to be recognized as such by the agent itself, so that I don't have to explicitly say "do this in parallel" or issue N separate requests.
2. As a user, I want a single request for exactly one new scene to behave exactly as it does today, so that the simple case isn't slowed down or complicated by plan machinery it doesn't need.
3. As a user, I want to see the agent's plan (which scenes it intends to build) as soon as it's decided, so that I know what to expect before generation finishes.
4. As a user, I want the scenes in a declared plan to generate concurrently rather than one-by-one, so that a multi-scene request completes in roughly the time of the slowest scene, not the sum of all of them.
5. As a user, I want each scene in a parallel plan to retry and self-correct on generation or render failure exactly as scenes do today, so that parallelism doesn't come at the cost of reliability.
6. As a user, I want to see live, per-scene status (pending/generating/rendering/done/error) for every scene in the plan, plus an overall X/N-complete readout, so that I can tell at a glance how the batch is progressing.
7. As a user, I want the progress view to be scoped to the current plan (not a global firehose of every tool call across every sub-agent), so that I can follow the batch's progress without noise.
8. As a user, I want the scenes from a completed plan to be automatically arranged into a play sequence once they're all done, so that I don't have to manually sequence a batch I just asked for.
9. As a user, I want plan completion to stop short of merging into a single physical video file, so that merging remains a deliberate, separate action I take explicitly.
10. As a user, I want no artificial cap on how many scenes a plan can dispatch in parallel, so that the system doesn't second-guess a batch size I intentionally requested; I understand that asking for an extremely large batch is my own responsibility to avoid.
11. As a user, I want an edited scene's stored description to reflect the history of what was asked for (original creation prompt plus each edit instruction), so that the description doesn't silently go stale after the first edit.
12. As a developer extending this later, I want the plan's `operation` field to already model both `"create"` and `"edit"` even though only `"create"` is implemented now, so that mixed create+edit plans are a natural extension rather than a schema rework.
13. As a developer, I want the chat agent's provider (currently OpenCode Zen, later possibly Claude Code CLI) to remain fully decoupled from this feature's logic, so that switching providers stays a config change.

## Implementation Decisions

- **New tool: `declare_plan`.** Signature: `declare_plan(scenes: list[{name: str, description: str, operation: "create" | "edit"}])`. The orchestrator must call this exactly once, before spawning any sub-agents, purely to register the plan for observability. This round, only `operation: "create"` is handled by execution logic; `"edit"` is accepted in the schema for forward-compatibility but not acted on.
- **Implicit trigger, no explicit mode switch.** The orchestrator's own `write_todos`-style reasoning (guided by an update to `_CHAT_SYSTEM_PROMPT`) decides whether a request decomposes into ≥2 new scenes. Exactly one new scene continues straight through the existing direct `create_scene` call, completely unchanged. This is a system-prompt/reasoning change, not a new code path gating on scene count.
- **New `SubAgent`: `scene_builder`.** Defined per `deepagents.middleware.subagents.SubAgent`, with exactly one tool available to it: `create_scene(name, description)`. It relies entirely on `scene_manager`'s existing internal generation/render retry loop (`MAX_GENERATION_ATTEMPTS`, `MAX_RENDER_FIX_ATTEMPTS`) for self-correction — no new retry logic at the sub-agent level.
- **Parallel dispatch via existing `task()` tool.** The chat agent is built with `subagents=[scene_builder]` (via `deepagents.create_deep_agent()`), which auto-adds a `task(description, subagent_type)` tool. The orchestrator emits one `task(..., subagent_type="scene_builder")` call per declared scene in the same turn; LangGraph's `ToolNode` parallel `Send` API dispatches them concurrently. No new dispatch code is written — this is existing framework behavior being invoked correctly, not built.
- **No concurrency cap.** No semaphore, queue, or batch-size limit is introduced anywhere in this feature. Parallel fan-out is bounded only by whatever LangGraph/the provider naturally bound it by. Explicitly decided against adding one this round.
- **Progress reuses existing plumbing, no new endpoint.** `_extract_steps` in `server.py` already turns every tool call (including `declare_plan`) into a `{type: "tool_call", tool, args}` entry in `job["steps"]`. The frontend locates the `declare_plan` step to learn the plan's scene names and descriptions, then cross-references those names against the existing `GET /scenes` poll (already used by the main scene grid) to compute live per-scene state and an X/N-complete readout. No new backend route is added for this feature.
- **New frontend component: plan-tracker panel.** Reads the current chat job's step trace to find `declare_plan`, and the existing scenes poll, to render per-scene status badges plus an overall completion count, in the spirit of Claude Code's own subagent/task tracking UI. This is explicitly coarse-grained: no internal per-subagent tool-call streaming (e.g. LangGraph subgraph `stream_mode="updates", subgraphs=True`) is surfaced — that was considered and rejected as too much plumbing for the value it would add.
- **Finishing move: `set_sequence`, never `merge_scenes`.** Once every scene named in the declared plan has reached a terminal state (`done` or `error`), the orchestrator calls the existing `set_sequence` tool to arrange them into play order in `sequence.json`, reusing the existing `SequencePlayer`. `merge_scenes` (ffmpeg concat into a physical video) is never triggered automatically by this feature; it remains a separate, explicit, user-initiated chat action.
- **`edit_scene` description fix.** `edit_scene` currently rewrites `scene.py` but leaves `status.json`'s `description` field as the original creation prompt. Fix: append each edit instruction to the existing description as a running history, rather than replacing it or regenerating it via an extra LLM call. This is independent of the parallel-planning work above and has no other dependencies.
- **Provider-agnostic boundary preserved.** All model access continues to route through `agents.py`'s `build_agent()`/`run_agent()` and `zen_llm.py::get_zen_model()`. Nothing in `declare_plan`, the `scene_builder` sub-agent, or the plan-tracker frontend logic is allowed to assume OpenCode-specific behavior (e.g. which free model survives interrupt/resume) — that constraint stays isolated to the existing provider boundary so a future Claude Code CLI provider swap remains a config change.
- **Out of scope for this round, deliberately deferred to v2:** mixed create+edit plans (e.g. "edit these two scenes, create a new one, insert it between them in sequence"). The `operation` field and general machinery are shaped to extend to this later — adding `edit_scene` to the `scene_builder` toolset and wiring up the `operation` field — but that extension is not built now.

## Testing Decisions

- A good test here exercises the feature through the **HTTP seam that already exists** for all chat-driven scene operations — `POST /chat` to start a job and `GET /chat/{job_id}` to poll it — rather than reaching into deepagents/LangGraph internals (e.g. subgraph streaming) to assert on dispatch directly. That internal seam was explicitly considered and rejected as too brittle and too much plumbing for the value.
- This is the **first automated test seam in the repo** — there is no existing test suite or prior art to match conventions against, so this establishes the pattern for chat-driven feature tests going forward: drive `/chat` with a prompt engineered to require ≥2 new scenes, poll `/chat/{job_id}` to completion, then assert on:
  - the job's step trace contains a `declare_plan` step whose `args.scenes` lists ≥2 scenes with `operation: "create"`,
  - the step trace shows multiple `task(subagent_type="scene_builder")` calls attributable to the same orchestrator turn (evidence of parallel dispatch, not sequential one-at-a-time calls),
  - every scene named in the plan reaches a terminal `status.json` state (`done` or `error`),
  - `sequence.json` is updated to include the planned scenes in an order, once all are terminal,
  - `merge_scenes` is never invoked as part of this flow.
- A second, narrower case: drive `/chat` with a prompt requiring exactly one new scene, and assert no `declare_plan` step appears and behavior is identical to pre-feature `create_scene` handling — guarding the "unchanged single-scene path" decision.
- The `edit_scene` description fix is small enough to verify through the same HTTP seam: edit an existing scene via chat (or directly call the underlying function, if that's more direct for this one case) and assert the resulting `status.json` description contains both the original and the new edit instruction, not just the latest one.
- Out of scope for testing this round: the frontend plan-tracker panel's rendering, and true concurrency-under-load (e.g. asserting on wall-clock timing to prove parallelism beyond the step-trace evidence above).

## Out of Scope

- Mixed create+edit plans (deferred to v2, see Implementation Decisions).
- Any concurrency cap, queue, or throttling on parallel sub-agent dispatch.
- Fine-grained, per-subagent tool-call progress streaming in the frontend (LangGraph subgraph streaming).
- Automatic merging (`merge_scenes`) as part of plan completion — stays manual and explicit.
- The four previously-deprioritized chat/UI polish items (browser-visual-verify the confirm UI, error styling in the progress trace, cancel/abort for a running chat job, chat history persistence across page refresh) — valid future work, not part of this feature.
- Reconciling `docs/project_spec.md`'s stale stack description (Claude API/Docker/Redis) — worth cleaning up via `/domain-modeling` at some point, not blocking this feature.
- Any provider-specific hardening around OpenCode Zen; the provider boundary must stay exactly as decoupled as it is today.
- Automated frontend component tests for the plan-tracker panel, and wall-clock-timing-based proof of concurrency (see Testing Decisions).

## Further Notes

- This feature was scoped and its decisions grilled via `/grilling` in a prior session; see the handoff at the top of this thread for the full decision trail and architecture facts (deepagents `task()`/`Send` parallel-dispatch mechanism verified by reading `deepagents/middleware/subagents.py` source, existing chat/progress plumbing in `server.py` and `ChatPanel.jsx`).
- `docs/project_spec.md` sections #2 ("Multi-Scene / Large Animations") and #3 ("Todo-List / Progress Tracking") are the original stale-spec items this feature fulfills — worth a follow-up pass to reconcile that document once this ships, per `/domain-modeling`.
- No `CONTEXT.md` or `docs/adr/` exist in this repo yet, so no domain glossary or ADRs were available to check terminology or prior decisions against; this spec uses the terminology already established in `docs/project_spec.md` and the prior session's handoff.

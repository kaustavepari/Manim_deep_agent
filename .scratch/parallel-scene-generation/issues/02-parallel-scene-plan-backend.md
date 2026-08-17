# 02 — Parallel scene-plan generation (backend)

**What to build:** When a chat request implies two or more *new* scenes, the orchestrator should recognize that itself (no explicit keyword/trigger from the user), declare a plan up front via a new `declare_plan` tool, then dispatch one parallel sub-agent per scene so they generate concurrently rather than one at a time. Each sub-agent creates exactly one scene, reusing the existing per-scene generation/render/self-correction loop untouched. Once every scene in the declared plan reaches a terminal state, the orchestrator arranges them into play order via the existing `set_sequence` tool — never `merge_scenes`, which stays a separate, manual, explicit action. A request for exactly one new scene is unaffected and continues straight through today's direct `create_scene` call, with none of this plan machinery involved.

**Blocked by:** None — can start immediately.

**Status:** ready-for-agent

- [ ] New tool `declare_plan(scenes: list[{name, description, operation: "create" | "edit"}])` is available to the orchestrator and, when called, is captured in the chat job's existing step trace like any other tool call (no new endpoint required).
- [ ] Only `operation: "create"` is acted on by execution logic this round; `"edit"` is accepted in the schema but not wired to any behavior (forward-compatibility only).
- [ ] A new `scene_builder` sub-agent is defined with exactly one tool available to it: `create_scene(name, description)`.
- [ ] The chat agent is built with `subagents=[scene_builder]`, giving the orchestrator the framework's `task(description, subagent_type)` tool.
- [ ] The chat system prompt is updated so the orchestrator, on its own reasoning, calls `declare_plan` once and then emits one `task(..., subagent_type="scene_builder")` per declared scene in the same turn — verified this results in genuinely parallel dispatch (not the orchestrator serializing calls across multiple turns).
- [ ] A request for exactly one new scene produces no `declare_plan` step and behaves identically to the current direct `create_scene` path.
- [ ] No concurrency cap, queue, or semaphore is introduced anywhere in this flow — fan-out is bounded only by whatever the framework/provider naturally bound it by.
- [ ] Once every scene named in the plan reaches a terminal `status.json` state (`done` or `error`), the orchestrator calls `set_sequence` to arrange them in `sequence.json`. `merge_scenes` is never invoked automatically as part of this flow.
- [ ] All model access continues to route through the existing provider boundary (`agents.py` / `zen_llm.py`) — nothing in `declare_plan`, `scene_builder`, or the orchestrator wiring assumes OpenCode-specific behavior.
- [ ] A test drives `POST /chat` with a prompt engineered to require ≥2 new scenes, polls `GET /chat/{job_id}` to completion, and asserts: the step trace contains a `declare_plan` step listing ≥2 scenes with `operation: "create"`; multiple `task(subagent_type="scene_builder")` calls appear attributable to the same orchestrator turn; every planned scene reaches a terminal state; `sequence.json` is updated to include them; `merge_scenes` is never called.
- [ ] A second test drives `POST /chat` with a prompt requiring exactly one new scene and asserts no `declare_plan` step appears.

## Blocked by

None — can start immediately.

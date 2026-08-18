# 02 — `scene_editor` sub-agent + edits inside a plan

**What to build:** A new `scene_editor` sub-agent, scoped to exactly `edit_scene`,
mirroring the existing `scene_builder` spec (one-line system prompt forbidding
anything but its single tool call and reporting the result). Wire the orchestrator's
system prompt so that when an `EditItem` appears in a declared plan alongside another
operation (making it a multi-op request), the edit is dispatched via
`task(subagent_type="scene_editor")` rather than the orchestrator calling `edit_scene`
itself. `edit_scene` stays auto-approved — no `interrupt_on` change.

**Blocked by:** 01 — Typed discriminated-union `declare_plan` schema

**Status:** ready-for-agent

- [ ] `scene_editor` sub-agent exists, scoped to exactly `edit_scene`, matching
      `scene_builder`'s existing spec shape in `deep_agent_tools.py`.
- [ ] A request implying exactly one edit (no other operation) still skips
      `declare_plan` entirely and calls `edit_scene` directly, unchanged from today.
- [ ] A request mixing an edit with at least one other operation type (e.g. "edit
      scene A and delete scene B") produces a `declare_plan` call containing an
      `EditItem`, followed by a `task(subagent_type="scene_editor")` dispatch for it
      in the same wave.
- [ ] The edit dispatch requires no human approval before or during execution.
- [ ] The sub-agent's final report (done/error, and error message on failure) is
      visible in the job's step trace, matching how `scene_builder` results appear
      today.

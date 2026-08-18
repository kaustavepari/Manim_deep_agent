# 03 — `scene_deleter` sub-agent + sequential delete dispatch

**What to build:** A new `scene_deleter` sub-agent, scoped to exactly `delete_scene`,
mirroring `scene_builder`'s spec shape. As a declarative sub-agent it inherits the main
agent's `interrupt_on={"delete_scene": True}` automatically — no separate approval
wiring needed. Wire the orchestrator's system prompt so that when one or more
`DeleteItem`s appear in a declared plan, their `task(subagent_type="scene_deleter")`
calls are issued **one at a time** — waiting for each one's approval and result before
dispatching the next — never in the same parallel batch as other same-wave dispatches
(creates/edits). A single-delete-only request stays on today's direct, unplanned,
approval-gated path.

**Blocked by:** 01 — Typed discriminated-union `declare_plan` schema

**Status:** ready-for-agent

- [ ] `scene_deleter` sub-agent exists, scoped to exactly `delete_scene`, matching
      `scene_builder`'s existing spec shape.
- [ ] A request implying exactly one delete (no other operation) still skips
      `declare_plan` entirely and calls `delete_scene` directly, unchanged from today
      (including the existing approval gate).
- [ ] A request whose plan contains multiple `DeleteItem`s issues their
      `task(subagent_type="scene_deleter")` calls one at a time — the step trace shows
      no two `scene_deleter` dispatches pending/unresolved simultaneously.
- [ ] A request mixing a delete with another operation type in the same wave (e.g.
      "edit scene A and delete scene B") does not dispatch the delete concurrently with
      the other item's `task()` call.
- [ ] Each delete dispatched via `scene_deleter` still pauses for human approval before
      `delete_scene` executes, and a rejection leaves the scene undeleted, matching
      today's `POST /chat/{job_id}/confirm` behavior.
- [ ] The already-shipped approve-all/reject-all batch logic in `confirm_chat_job`
      continues to work correctly now that delete approvals are always single-action.

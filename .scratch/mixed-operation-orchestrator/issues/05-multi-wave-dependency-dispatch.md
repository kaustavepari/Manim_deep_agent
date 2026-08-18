# 05 — Multi-wave dependency dispatch

**What to build:** Update the orchestrator's system prompt so a request with a real
dependency between operations (e.g. "create two new scenes, then merge them with the
existing outro, then group that into a sequence") is handled as **waves**: the
orchestrator calls `declare_plan` with only the items that can run right now,
dispatches that wave's `task()` calls and any direct merge/sequence calls in the same
turn, waits for every dispatched item in the wave to reach a terminal state, then
reasons over the results and either declares the next wave (a fresh `declare_plan`
call) or produces its final reply. No `dependsOn`/`addBlocks` field is added — ordering
stays emergent from the orchestrator's own reasoning, the same pattern already used to
decide whether to plan at all. This is a system-prompt change reusing the existing
`task()`/parallel-`Send` dispatch mechanism, not a new scheduling code path.

**Blocked by:** 02 — `scene_editor` sub-agent + edits inside a plan, 03 — `scene_deleter` sub-agent + sequential delete dispatch, 04 — Merge/sequence as direct in-wave calls

**Status:** ready-for-agent

- [ ] A prompt with a real dependency (e.g. "create two new scenes then merge them")
      produces at least two separate `declare_plan` calls in the step trace, with the
      merge only appearing after both creates reach a terminal state.
- [ ] A prompt mixing independent operation types with no dependency between them
      (e.g. "edit scene A and delete scene B") still produces exactly one
      `declare_plan` wave containing both, per tickets 02/03 — waves collapse to one
      when nothing is actually dependent.
- [ ] Each wave's dispatched items (all `task()` calls plus any direct merge/sequence
      calls) are issued in the same turn as that wave's `declare_plan` call.
- [ ] The orchestrator does not declare a later wave until every item in the current
      wave has reached a terminal state (done/error, or approved/rejected for
      deletes).
- [ ] A three-or-more-wave chain (e.g. create → merge → sequence, each depending on the
      last) produces the corresponding number of separate `declare_plan` calls in
      order.

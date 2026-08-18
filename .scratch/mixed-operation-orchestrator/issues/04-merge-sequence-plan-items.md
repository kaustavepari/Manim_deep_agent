# 04 — Merge/sequence as direct in-wave calls

**What to build:** Wire the orchestrator's system prompt so that when `MergeItem` or
`SequenceItem` entries appear in a declared plan, the orchestrator calls
`merge_scenes`/`set_sequence` directly itself (no sub-agent wrapper, no `task()` call)
once their wave is reached — matching the spec's decision that these are fast,
self-correction-free operations that don't need dispatch isolation. Single-merge-only
or single-sequence-only (and `delete_sequence`) requests stay on today's direct,
unplanned path, unchanged.

**Blocked by:** 01 — Typed discriminated-union `declare_plan` schema

**Status:** ready-for-agent

- [ ] A request implying exactly one merge or one sequence change (no other operation)
      still skips `declare_plan` entirely and calls `merge_scenes`/`set_sequence`
      directly, unchanged from today.
- [ ] A request whose plan contains a `MergeItem` and/or `SequenceItem` alongside
      another operation type produces a `declare_plan` call including them, and the
      orchestrator calls `merge_scenes`/`set_sequence` directly (not via `task()`) once
      that item's wave is reached.
- [ ] No sub-agent is added for `merge_scenes`, `set_sequence`, or `delete_sequence`.
- [ ] The direct call's result (done/error) is visible in the job's step trace the same
      way `merge_scenes`/`set_sequence` results appear today outside a plan.

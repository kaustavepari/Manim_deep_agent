# 01 — Typed discriminated-union `declare_plan` schema

**What to build:** Replace `declare_plan`'s current `PlannedScene { name, description,
operation: create|edit }` item shape with a discriminated union of one typed item per
operation: `CreateItem { name, description }`, `EditItem { name, instruction }`,
`DeleteItem { name }`, `MergeItem { names: list[str], output_name }`,
`SequenceItem { name, scenes: list[str] }`, each tagged by an `operation` literal.
`declare_plan(items: list[CreateItem | EditItem | DeleteItem | MergeItem |
SequenceItem])` replaces `declare_plan(scenes: ...)`. This is a prefactor — no new
dispatch behavior yet. The existing single-create and multi-create-only paths must
behave exactly as they do today, end to end, on top of the new schema.

**Blocked by:** None — can start immediately.

**Status:** ready-for-agent

- [ ] `declare_plan`'s tool schema accepts the five typed item shapes above, tagged by
      an `operation` discriminator, in place of the old `PlannedScene` shape.
- [ ] A request implying exactly one new scene still skips `declare_plan` entirely and
      calls `create_scene` directly, unchanged from today.
- [ ] A request implying two or more new scenes still produces one `declare_plan` call
      (now using `CreateItem`s) followed by one `task(subagent_type="scene_builder")`
      call per scene in the same turn, exactly as today.
- [ ] The existing `tests/test_chat_parallel_scenes.py` suite passes unmodified against
      the new schema.
- [ ] No sub-agent or new tool wiring for edit/delete/merge/sequence items is added in
      this ticket — those item types can be declared but nothing yet acts on them beyond
      what already exists.

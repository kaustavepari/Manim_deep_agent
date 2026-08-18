# 07 — `WorkflowPanel` multi-wave rendering

**What to build:** Change `deriveWorkflow` (currently: finds the *first*
`declare_plan` call and renders one flat lane list) to find *every* `declare_plan`
call in the job's step trace, in order, and render each as its own "Plan" block with
its own lanes and its own done/failed/skipped count — stacked top-to-bottom in arrival
order. Pure client-side derivation change against data already exposed (the chat job's
step trace plus the existing `/scenes` poll) — no new backend endpoint. Reuse the
existing single generic `Lane` component for every operation type in every wave; vary
only the header label (e.g. "create scene_x", "delete scene_y", "merge → output_z")
and the expanded detail text by `operation`. Distinct per-type visual treatments
(merge convergence chips, sequence chip trains) are explicitly out of scope this round.

**Blocked by:** 02 — `scene_editor` sub-agent + edits inside a plan, 03 — `scene_deleter` sub-agent + sequential delete dispatch, 04 — Merge/sequence as direct in-wave calls

**Status:** ready-for-agent

- [ ] `deriveWorkflow` scans the full step trace for every `declare_plan` call (not
      just the first) and returns one workflow "block" per call, in arrival order.
- [ ] Each block renders its own stacked lane list and its own
      done/failed/skipped-of-total count, independent of other blocks.
- [ ] The existing generic `Lane` component is reused unmodified in structure for every
      operation type (create/edit/delete/merge/sequence) — only header label and
      expanded detail text differ per `operation`.
- [ ] A single-wave plan (today's multi-create case) renders identically to before this
      change — no visual regression for the existing case.
- [ ] A synthetic/fixture step trace with two or more `declare_plan` calls renders two
      or more stacked blocks (verified manually or via a fixture-driven check, per the
      spec's "no automated frontend component tests" scope).

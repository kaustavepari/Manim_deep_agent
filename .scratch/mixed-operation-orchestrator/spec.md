# Mixed-Operation Orchestrator & Multi-Wave Workflow Tracker

Status: ready-for-agent

## Problem Statement

Today the chat orchestrator only ever decomposes a request into a plan when
it implies **two or more brand-new scenes** — `declare_plan` and parallel
`scene_builder` dispatch exist for exactly that one case
(`.scratch/parallel-scene-generation/spec.md`). Every other operation —
editing an existing scene, deleting one, merging several into an output
video, grouping scenes into a named sequence — is handled as a single flat
tool call the main chat agent issues itself, with no plan, no sub-agent, and
nothing for the workflow tracker to show.

That's fine for a request that's genuinely one operation. It falls apart the
moment a user's single prompt mixes operation types — e.g. "create two new
scenes about X and Y, then merge them with the existing outro, then group
that into a sequence" or "clean up these three failed scenes and regenerate
them correctly." The orchestrator has no structured way to break a request
like that into ordered, dependency-aware units of work, no sub-agent
scoped to edit or delete, and the frontend has nothing to show beyond a
scrolling chat log. Two concrete failures were already observed from this
gap: a bulk "clean up and regenerate" request crashed outright (Number of
human decisions (1) does not match number of hanging tool calls (3) — since
fixed as an approve-all/reject-all batch workaround, not a real
per-operation plan), and there is no live view of "what is the agent
actually doing right now" for anything other than a multi-create batch.

## Solution

Generalize today's single-purpose "declare a batch of new scenes, dispatch
one sub-agent per scene" mechanism into a general mixed-operation
orchestrator:

- `declare_plan` becomes typed to accept any mix of create/edit/delete/merge/
  sequence items, not just new scenes.
- Two new narrowly-scoped sub-agents (`scene_editor`, `scene_deleter`) join
  the existing `scene_builder`, so edit and delete operations get the same
  isolated, single-tool dispatch pattern creates already have.
- `merge_scenes`/`set_sequence`/`delete_sequence` stay direct tool calls the
  orchestrator issues itself — no sub-agent wrapper, since they're fast and
  have no self-correction loop to isolate.
- Requests with real dependencies (merge-after-create, sequence-after-merge)
  are handled as **waves**: the orchestrator declares and dispatches only
  what can run right now, waits for it to settle, then reasons about and
  declares the next wave itself. There is no explicit dependency graph the
  orchestrator fills in up front — ordering is emergent from the
  orchestrator's own turn-by-turn reasoning, the same way it already decides
  when to trigger a plan at all.
- Deletes never dispatch in parallel with each other, even within a wave —
  `scene_deleter` calls are issued one at a time, so at most one delete
  approval is ever pending, avoiding concurrent-interrupt/resume handling
  across parallel LangGraph branches entirely.
- A wave that fails partway (an item errors, or a delete is rejected) doesn't
  abort the whole request — the orchestrator keeps going with whatever else
  is still independent, skips anything downstream of the failure, and
  reports plainly what ran, what didn't, and why.
- The frontend's `WorkflowPanel` renders one stacked lane-group per wave, in
  arrival order, reusing one generic `Lane` component for every operation
  type (only the header label and expanded detail text differ per type) —
  this round ships the functional multi-wave/multi-type view, not
  per-type visual treatments.

Single-operation requests are unaffected: one edit, one delete, one merge,
one sequence change continues straight through today's direct tool call,
with no plan machinery, exactly as a single new scene does today.

## User Stories

1. As a user, I want a single request that mixes several different kinds of
   operations (create, edit, delete, merge, sequence) to be recognized by
   the orchestrator as a multi-step plan, so that I don't have to split it
   into separate messages myself.
2. As a user, I want a request that implies exactly one operation of any
   kind (not just "one new scene") to behave exactly as it does today — no
   plan, no sub-agent dispatch — so that simple requests stay fast and
   simple.
3. As a user, I want edits dispatched to their own isolated sub-agent when
   they're part of a multi-op plan, so that a batch of edits gets the same
   reliability (retry/self-correction) benefits creates already have.
4. As a user, I want deletes dispatched to their own isolated sub-agent when
   they're part of a multi-op plan, so that destructive operations stay
   just as gated behind approval as they are today, even inside a larger
   plan.
5. As a user, I want a plan that includes a step depending on an earlier
   step's output (e.g. "merge the two scenes you just created") to wait for
   that earlier step to actually finish before starting, so that the
   dependent step doesn't run against incomplete or missing input.
6. As a user, I want to see the agent's plan broken into waves as it
   declares them, not just one flat list, so that I can tell which
   operations are running now versus queued behind a dependency.
7. As a user, I want each operation in a plan to show its own live status
   (queued/dispatched/running/done/failed/skipped) in the workflow tracker,
   so that I can tell at a glance how a mixed batch is progressing.
8. As a user, when I'm asked to approve or reject a delete that's part of a
   larger plan, I want that approval to only ever be for one delete at a
   time, so that the approval prompt is never ambiguous about what I'm
   agreeing to.
9. As a user, if one operation in a plan fails or I reject a delete, I want
   the rest of the plan to keep going wherever it doesn't depend on the
   failed step, rather than the whole request being abandoned.
10. As a user, I want any operation that was skipped because something it
    depended on failed or was rejected to be clearly marked as skipped (not
    silently missing, not shown as still queued forever), so that I
    understand why part of my request didn't happen.
11. As a user, I want a final summary of a multi-op plan — what succeeded,
    what failed, what was skipped and why — so that I don't have to
    reconstruct the outcome myself from the workflow tracker.
12. As a user, I want merges and sequence changes that are part of a plan to
    run immediately once their dependencies are met, without needing their
    own sub-agent dispatch overhead, so that fast bookkeeping-style
    operations aren't artificially slowed down.
13. As a developer extending this later, I want each operation type's plan
    item to be its own typed shape (not a generic bag of args), so that
    adding a new operation type or a new required field to an existing one
    is a schema change the LLM is guided by, not a runtime surprise.
14. As a developer, I want the wave-by-wave dispatch pattern to reuse the
    existing `task()`/parallel-`Send` mechanism already proven for
    multi-create plans, so that this isn't a new dispatch mechanism to
    build and maintain in parallel with the old one.
15. As a developer, I want the multi-wave workflow view to be derived purely
    from data the backend already exposes (the chat job's step trace plus
    the existing `/scenes` poll), so that no new backend endpoint is
    required to support it.

## Implementation Decisions

- **`declare_plan` schema becomes a discriminated union.** Replace the
  current `PlannedScene { name, description, operation: create|edit }` item
  shape with one typed item per operation, tagged by an `operation` literal
  discriminator:
  - `CreateItem { name, description }` (`operation: "create"`)
  - `EditItem { name, instruction }` (`operation: "edit"`)
  - `DeleteItem { name }` (`operation: "delete"`)
  - `MergeItem { names: list[str], output_name }` (`operation: "merge"`)
  - `SequenceItem { name, scenes: list[str] }` (`operation: "sequence"`)

  `declare_plan(items: list[CreateItem | EditItem | DeleteItem | MergeItem |
  SequenceItem])` replaces the current `declare_plan(scenes: ...)`. Each
  field maps directly to the existing tool it will feed
  (`create_scene`/`edit_scene`/`delete_scene`/`merge_scenes`/`set_sequence`),
  so no new field is invented that the underlying tools don't already
  accept.

- **Two new sub-agents, matching the existing `scene_builder` pattern
  exactly.** `scene_editor` (scoped to exactly `edit_scene`) and
  `scene_deleter` (scoped to exactly `delete_scene`), each a `SubAgent` spec
  with a one-line system prompt that forbids doing anything but its single
  tool call and reporting the result, mirroring `scene_builder`'s existing
  spec in `deep_agent_tools.py`. `merge_scenes`, `set_sequence`, and
  `delete_sequence` get no sub-agent — the orchestrator calls them directly
  from the main chat agent's own toolset, as it does today.

- **Waves, not an explicit dependency graph.** No `dependsOn`/`addBlocks`
  field is added to plan items. The orchestrator calls `declare_plan` once
  per wave — only the items that can run right now — dispatches that wave's
  `task()` calls (and any direct merge/sequence calls) in the same turn,
  waits for the wave to fully settle (every dispatched item reaches a
  terminal state), then reasons over the results and either declares the
  next wave or produces its final reply. This is a system-prompt change
  (guiding the orchestrator to recognize dependent operations and only plan
  what's currently runnable), not a new scheduling code path — the same
  "orchestrator's own reasoning decides" pattern already used to decide
  *whether* to plan at all.

- **Deletes are always dispatched sequentially, even within a wave.** If a
  wave's plan contains multiple `DeleteItem`s, the orchestrator issues their
  `task(subagent_type="scene_deleter")` calls one at a time — waiting for
  each one's approval and result before dispatching the next — rather than
  in the same parallel batch as any `CreateItem`/`EditItem`s in that wave.
  This keeps the existing single-batch approve/reject resume logic
  (`app/server.py`'s `confirm_chat_job`) correct without needing to handle
  multiple concurrent interrupts from parallel LangGraph branches.
  `scene_deleter`, as a declarative `SubAgent`, inherits the main agent's
  `interrupt_on={"delete_scene": True}` config automatically (confirmed from
  the deepagents source: declarative sub-agents inherit top-level
  `interrupt_on` unless they override it) — no separate approval wiring is
  needed for it.

- **`edit_scene` stays auto-approved.** `interrupt_on` is not extended to
  cover `edit_scene`/`scene_editor` — only `delete_scene` requires human
  approval, unchanged from today.

- **Partial-failure semantics: keep going, skip downstream.** When an item
  in a wave errors out, or a delete is rejected, the orchestrator does not
  abort the remaining plan. It continues dispatching any later wave or
  same-wave item that doesn't depend on the failed/rejected one, and skips
  anything that does (e.g. a planned merge that named a scene which just
  errored). The step-status model gains a `skipped` state alongside the
  existing `queued/dispatched/generating/rendering/done/failed`, and the
  orchestrator's final reply must state plainly what ran, what failed/was
  rejected, and what was skipped as a consequence.

- **`WorkflowPanel` renders one stacked block per wave.** `deriveWorkflow`
  (currently: finds the *first* `declare_plan` call and renders one flat
  lane list) changes to find *every* `declare_plan` call in the job's step
  trace, in order, and render each as its own "Plan" block with its own
  lanes and its own done/failed/skipped count — stacked top-to-bottom in
  arrival order. This is a pure client-side derivation change; no new
  backend endpoint. The existing single generic `Lane` component is reused
  for every operation type in every wave — only the header label (e.g.
  "create scene_x", "delete scene_y", "merge → output_z") and the expanded
  detail text vary by `operation`; distinct per-type visual treatments
  (merge convergence chips, sequence chip trains) are explicitly deferred.

- **Checkpointer stays `InMemorySaver`.** Not addressed by this feature —
  a server restart mid-plan still hard-errors the whole job via
  `_reconcile_chat_jobs_on_startup`, same as today, just now potentially
  losing more accumulated wave progress. Explicitly out of scope; revisit
  independently if it becomes a real pain point.

- **The already-shipped approve-all/reject-all batch fix stays as the
  general safety net.** `confirm_chat_job`'s "one decision applied to every
  pending action" behavior (from the interrupt-count-mismatch bugfix) is
  not removed — it remains correct because deletes never batch together
  under this design (previous point), so in practice a delete-approval
  interrupt is now always for exactly one action, matching approve-all/
  reject-all's assumption naturally rather than by coincidence.

- **Provider-agnostic boundary preserved.** All new sub-agents and direct
  tool calls continue to route through the existing `agents.py::build_agent()`
  provider seam. Nothing in the new plan-item schema, `scene_editor`/
  `scene_deleter`, or the wave-dispatch system-prompt logic is allowed to
  assume which provider (`zen`/`claude_cli`) is active.

## Testing Decisions

- Same seam as the existing parallel-scene-generation tests
  (`tests/test_chat_parallel_scenes.py`): drive the real chat agent through
  `POST /chat` + `GET /chat/{job_id}` — no mocking of the LLM or the
  Manim/ffmpeg pipeline, no reaching into LangGraph/deepagents internals for
  assertions. Prompts should stay engineered toward trivial, fast-to-render
  scenes, matching existing test conventions.
- New/extended cases to cover through that seam:
  - A prompt that implies exactly one operation of a non-create type (one
    edit, one delete, one merge, one sequence change) produces no
    `declare_plan` step and behaves identically to today's direct tool-call
    path — guarding the "unchanged single-op path" decision for each
    operation type, not just single-create.
  - A prompt that mixes independent operation types with no dependency
    between them (e.g. "edit scene A and delete scene B") produces one
    `declare_plan` wave containing both a `scene_editor` and a
    `scene_deleter` dispatch, and (per the sequential-delete decision) the
    delete's `task()` call does not overlap with the edit's in the step
    trace.
  - A prompt with a real dependency (e.g. "create two new scenes then merge
    them") produces at least two separate `declare_plan` calls in the step
    trace (two waves), with the merge only appearing after both creates
    reach a terminal state.
  - A plan containing multiple deletes issues their `task()` calls
    one-at-a-time (assert on step-trace ordering: no two
    `scene_deleter` dispatches are both pending/unresolved simultaneously).
  - A plan where one item errors: assert the step trace/job reply reflects
    that independent later work still proceeded, and anything downstream of
    the failed item was not attempted.
  - A plan where a delete is rejected via `POST /chat/{job_id}/confirm`:
    assert the target scene is not deleted, and independent parts of the
    same plan still complete.
- Out of scope for testing this round: `WorkflowPanel`'s wave-rendering UI
  (no automated frontend component tests, matching the existing plan-tracker
  panel precedent), and wall-clock timing-based proof of within-wave
  parallelism.

## Out of Scope

- An explicit dependency graph (`dependsOn`/`addBlocks`-style fields on plan
  items) — ordering stays emergent from orchestrator reasoning across waves,
  not a declared, code-enforced schedule.
- Parallel dispatch of multiple deletes within a wave, and the concurrent-
  interrupt/resume handling that would require.
- Requiring approval for `edit_scene`.
- Sub-agent wrappers for `merge_scenes`/`set_sequence`/`delete_sequence`.
- Durable (restart-surviving) chat checkpointer — stays `InMemorySaver`.
- Distinct visual lane treatments per operation type in `WorkflowPanel`
  (merge/sequence-specific chip UIs) — v1 ships one generic lane, label/detail
  text only.
- A structured, per-lane "reason skipped" data field — the skip reason is
  communicated in the orchestrator's final chat reply, not necessarily as
  structured data the workflow panel itself surfaces per-lane (open loose
  end noted below).
- A unit-level/schema-only test seam for the new discriminated-union
  `declare_plan` item types — covered end-to-end through the HTTP seam only.

## Further Notes

- This spec was scoped via `/mattpocock-skills:grilling` in this session;
  see that conversation for the full decision trail, including the
  deepagents source confirmation that declarative `SubAgent`s inherit
  top-level `interrupt_on` by default.
- Immediately prior to this session, the interrupt-count-mismatch bug
  ("Number of human decisions (1) does not match number of hanging tool
  calls (3)") was fixed as a standalone change: `pending_action` →
  `pending_actions` (list), with `confirm_chat_job` applying one decision to
  every pending action in a batch. This spec's "deletes never parallelize"
  decision means that fix's approve-all/reject-all behavior degenerates to
  the single-action case in practice for delete approvals going forward,
  but the fix itself is not being reverted or replaced.
- Loose end flagged but not resolved in grilling: exactly how "skipped, and
  why" surfaces to the frontend (structured per-lane data vs. plain text in
  the final chat reply) is left to implementation judgment within the
  "Solution"/"Implementation Decisions" constraints above, not pinned down
  further.
- `docs/research/agent-task-tracking-ux.md` (existing research doc in this
  repo) surveys how Claude Agent SDK, OpenAI Assistants/Responses APIs,
  Cursor, Devin, and CrewAI model task/step tracking; it was written before
  this spec and assumes a different (Node/TypeScript) stack in places, but
  its cross-vendor findings on hierarchy, status enums, and live-progress
  patterns informed this spec's `skipped`-state and stacked-wave decisions.
- No `CONTEXT.md` or `docs/adr/` exist in this repo yet, so no domain
  glossary or ADRs were available to check terminology against; this spec
  reuses terminology already established in the prior
  `parallel-scene-generation` spec (`declare_plan`, sub-agent, plan) and
  extends it with "wave" and "operation item" as new vocabulary.

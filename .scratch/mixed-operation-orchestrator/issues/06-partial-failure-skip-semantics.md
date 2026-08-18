# 06 — Partial-failure & skip semantics

**What to build:** When an item in a wave errors out, or a delete is rejected, the
orchestrator must not abort the remaining plan. It continues dispatching any later
wave or same-wave item that doesn't depend on the failed/rejected one, and skips
anything that does (e.g. a planned merge that named a scene which just errored). Add a
`skipped` step-status state alongside the existing
`queued/dispatched/generating/rendering/done/failed`. The orchestrator's final reply
must state plainly what ran, what failed/was rejected, and what was skipped as a
consequence.

**Blocked by:** 05 — Multi-wave dependency dispatch

**Status:** ready-for-agent

- [ ] A plan where one item errors: independent later work (items not depending on the
      failed one) still proceeds and reaches its own terminal state.
- [ ] A plan where one item errors: anything downstream of the failed item (e.g. a
      merge naming the errored scene) is never dispatched, and is identifiable as
      `skipped` rather than left `queued` forever or silently missing.
- [ ] A plan where a delete is rejected via `POST /chat/{job_id}/confirm`: the target
      scene is not deleted, independent parts of the same plan still complete, and
      anything downstream of that delete is marked `skipped`.
- [ ] The orchestrator's final chat reply explicitly lists what succeeded, what
      failed/was rejected (with the error/rejection reason), and what was skipped and
      why — not just a generic "something went wrong."
- [ ] The already-shipped approve-all/reject-all batch fix in `confirm_chat_job` is not
      removed or altered by this change.

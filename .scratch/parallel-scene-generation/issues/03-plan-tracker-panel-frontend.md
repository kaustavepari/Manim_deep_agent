# 03 — Frontend plan-tracker panel

**What to build:** A user who kicks off a multi-scene chat request should see a live, plan-scoped progress panel — not just the generic chat step trace. The panel finds the plan (scene names/descriptions) from the current chat job's step trace, cross-references those names against the existing scene-grid poll to learn each scene's live state, and renders per-scene status badges plus an overall X/N-complete readout, in the spirit of Claude Code's own subagent/task tracking UI. This is deliberately coarse-grained — no per-subagent internal tool-call streaming.

**Blocked by:** 02 — Parallel scene-plan generation (backend). This ticket needs a real `declare_plan` step in the job trace and real per-scene states from `GET /scenes` to read; it has nothing to render against until 02 lands.

**Status:** ready-for-agent

- [ ] New panel component locates the `declare_plan` step (if any) in the current chat job's step trace and reads its `scenes` list (names, descriptions).
- [ ] The panel cross-references those scene names against the existing `GET /scenes` poll (already used by the main scene grid) — no new backend endpoint is introduced for this.
- [ ] Each scene in the plan is shown with its live status (`pending`/`generating`/`rendering`/`done`/`error`).
- [ ] An overall "X/N complete" readout is shown for the plan.
- [ ] When a chat job's trace has no `declare_plan` step (i.e. the single-scene path), the panel doesn't appear or interfere with the existing chat UI.
- [ ] No fine-grained per-subagent tool-call streaming is added — this stays scoped to the plan-level view described above.
- [ ] Verified manually: a real multi-scene chat request in the browser shows the panel appear with the correct scene list, updates live as scenes progress, and reflects the final done/error states correctly. (No automated frontend test for this ticket, per the spec's testing scope.)

## Blocked by

- 02 — Parallel scene-plan generation (backend)

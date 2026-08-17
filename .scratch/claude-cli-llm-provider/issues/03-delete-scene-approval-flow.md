# 03 — delete_scene human-approval pause/resume correctness

**What to build:** Confirm — and fix if needed — that the existing human-approval pause before `delete_scene` (`interrupt_on`) and its resume via the `InMemorySaver` checkpointer round-trip correctly when the tool call that triggers the pause was produced by `ClaudeCliChatModel`'s marker-parsed protocol rather than a native function-calling model. This is called out as its own slice rather than assumed to follow automatically from ticket 02, because this exact class of failure — tool-call/reasoning state not surviving checkpoint serialization for a given model — has already broken once in this codebase for a different provider swap (the existing `hy3-free`-vs-`deepseek-v4-flash-free` "thinking mode" comment in `server.py`).

**Blocked by:** 02 — needs working orchestrator tool-calling to produce a `delete_scene` call at all.

- [x] With `LLM_PROVIDER=claude_cli` set, asking chat to delete an existing scene correctly pauses for human approval (the same pause behavior as under the Zen provider today).
- [x] Approving the pause resumes the conversation correctly and the scene is deleted.
- [x] Rejecting the pause resumes the conversation correctly, the scene is *not* deleted, and the agent reports back that it didn't proceed because the user declined.
- [x] If checkpoint round-tripping breaks for this provider's `AIMessage`/`tool_calls` shape, the fix lands here (scope TBD until reproduced — could be a serialization adjustment in `claude_cli_llm.py`, or a documented constraint, depending on what's actually found). **Not reproduced** — see Comments.
- [x] Live demo: run both the approve and reject paths once each under `LLM_PROVIDER=claude_cli` and confirm correct behavior in both.

## Comments

- Ran the approve and reject paths (each against a disposable scene, `InMemorySaver` checkpointer, real `claude` CLI, no model override) via the real `/chat` → `waiting_confirmation` → `/chat/{job_id}/confirm` HTTP seam:
  - **Approve**: paused correctly with `pending_action` naming `delete_scene` and the right args; approving resumed the graph, the scene was actually deleted, and the agent reported success.
  - **Reject**: paused the same way; rejecting resumed the graph, the scene was *not* deleted, and the agent correctly reported it declined to proceed.
- No checkpoint round-tripping issue found — this provider's `AIMessage.tool_calls` (populated by `claude_cli_llm.py`'s marker parsing, same shape as any other model's) survived `InMemorySaver` serialization and resume cleanly on both paths, unlike the precedent `hy3-free`-vs-`deepseek-v4-flash-free` "thinking mode" break referenced in this ticket's description. No code changes were needed here — issues 01/02 already produce a standard `AIMessage`/`tool_calls` shape with nothing provider-specific (no reasoning/thinking content) that could fail to round-trip.
- One thing checked along the way, not a bug: on the first reject run the agent's reply said "No reason was given" despite a reject reason being passed. Traced this by logging the actual prompt sent on the follow-up turn — the reason text (`ToolMessage.content`, via `langchain`'s `human_in_the_loop` middleware) *was* present and correctly rendered into the transcript by `_transcript()`. A second reject run with a different reason had the agent quote it back correctly ("...noting you need it for a demo"). Concluded this was model phrasing variance on that one turn, not a plumbing defect — same class of thing that could happen under any provider, out of scope for this ticket.

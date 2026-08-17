# 01 — Fix stale description on edit_scene

**What to build:** When a user edits an existing scene (via chat or direct call), the scene's stored description should reflect the full history of what was asked for — the original creation prompt plus every edit instruction since — instead of staying frozen at the original creation prompt forever. The fix is a simple append, not an LLM-regenerated summary.

**Blocked by:** None — can start immediately.

**Status:** ready-for-agent

- [ ] Editing a scene appends the edit instruction to the existing `description` field in `status.json`, rather than leaving it unchanged or replacing it.
- [ ] No extra LLM call is introduced to regenerate or summarize the description — it's a plain append of the edit instruction text.
- [ ] `scene.py` continues to be rewritten by the edit exactly as it is today; only the description-handling changes.
- [ ] A test (via the `/chat` HTTP seam, or a direct call to the underlying edit function if more direct) asserts that after two sequential edits to a scene, its `status.json` description contains the original creation prompt and both edit instructions, not just the latest one.

## Blocked by

None — can start immediately.

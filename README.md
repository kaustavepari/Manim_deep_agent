# Manim Deep Agent

A deep-agent app for generating Manim (mathematical animation) scenes from natural language,
with real planning, parallel sub-agent generation, self-correction, and a chat-driven UI —
not a single "generate once" LLM call. See `docs/project_spec.md` for the original design
notes (historical — several details below have since diverged from it, this README reflects
current behavior).

## Architecture

- **Backend**: FastAPI (`app/server.py`), file-system-first state — every scene is an
  independent folder under `project/scenes/{name}/` (`scene.py`, `render.mp4`, `status.json`),
  never referencing another scene or a shared asset, so scenes generate and render fully in
  parallel.
- **Orchestration**: a [deepagents](https://github.com/hwchase17/deepagents)/LangGraph chat
  agent (`app/server.py`'s `_get_chat_agent`) with real tool-calling — list/create/edit/render/
  delete scenes, group them into named sequences, merge them into a single video — plus a
  `scene_builder` sub-agent dispatched in parallel (one per scene) for multi-scene requests.
  Destructive actions (`delete_scene`) pause for human approval via LangGraph's
  `interrupt_on` + a checkpointer before executing.
- **LLM provider**: swappable behind one seam (`app/agents.py::build_agent`) —
  **OpenCode Zen** (default, no Anthropic API key needed) or **Claude CLI**
  (`LLM_PROVIDER=claude_cli`, shells out to your own authenticated `claude` CLI). See
  `docs/adr/0001-marker-based-tool-calling-for-claude-cli-provider.md` for why the latter
  fakes tool-calling via a prompt-injected marker protocol instead of MCP.
- **Rendering**: real `manim` CLI subprocess per scene, with self-correcting retries (feed the
  render error back to the LLM and try again) up to a bounded attempt count.
- **Sequences**: named, independent, freely-editable groupings of existing scenes
  (`project/sequences.json`) — a scene can belong to any number of them. Playing one renders a
  fresh gapless video via ffmpeg stream-copy concat (`app/sequence_manager.py::render_preview`),
  not client-side clip-switching.
- **Merges**: `merge_scenes` permanently concatenates named scenes into one standalone output
  video, shown separately under "Merged Outputs" — distinct from a sequence (metadata-only,
  freely editable, no separate export).
- **Frontend**: React + Vite (`frontend/`), polls the backend for live scene/sequence/merge
  state, no separate state store.

## Setup

**Backend**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
Also needs `ffmpeg` and `manim`'s own dependencies (e.g. a LaTeX install if you use Tex/MathTex
in scenes — the built-in generation prompts avoid it and use plain `Text` instead, precisely to
sidestep that dependency) on PATH.

**Frontend**
```powershell
cd frontend
npm install
```

**Config** — copy `.env.example` to `.env` at the repo root and set `LLM_PROVIDER`:
- `zen` (default if `.env`/the var is omitted) — needs `opencode auth login` done once.
- `claude_cli` — needs the `claude` CLI installed and `claude auth login` done once; shells out
  to your own Claude Code subscription rather than a metered API key.

`.env` is gitignored — it won't travel with a fresh clone, re-create it there too.

## Running

Two terminals, both from the repo root:

```powershell
# backend
.venv\Scripts\Activate.ps1
python -m uvicorn app.server:app --host 127.0.0.1 --port 8420

# frontend
cd frontend
npm run dev
```
Open the URL Vite prints (`http://localhost:5173`). The dev server proxies `/scenes`,
`/sequences`, `/merges`, `/chat` to the backend on 8420.

## Testing

```powershell
pytest
```
Most of the suite (`app/test_claude_cli_llm.py`, `app/test_scene_manager_edit_description.py`)
is fast and mocked — no LLM calls. `tests/test_chat_parallel_scenes.py` is deliberately not
mocked (drives the real chat agent against the real model provider and a real `manim` render,
per its own docstring) and is slow — expect real wall-clock minutes, not seconds.

## Where things are documented

- **`CLAUDE.md`** — repo conventions for agent sessions (issue tracker, triage labels, domain
  docs) working in this repo.
- **`.scratch/<feature>/`** — the issue tracker: one directory per feature, `spec.md` +
  numbered ticket files under `issues/`. `.scratch/mixed-operation-orchestrator/` is the
  currently-queued next slice of work (typed plan schema, edit/delete sub-agents, multi-wave
  dependency dispatch) — ready to pick up with `/implement` per ticket.
- **`docs/adr/`** — hard-to-reverse architectural decisions and why.
- **`docs/project_spec.md`** — original feature brainstorm (historical; the file-system schema,
  tool list, and stack described there have partially diverged from what's actually built —
  trust this README and the code over it for current behavior).
- **`docs/research/`** — background research docs (OpenCode Zen rate limits, agent
  task-tracking UX patterns) referenced by specific implementation decisions.

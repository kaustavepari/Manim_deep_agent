from __future__ import annotations

import json
import re
import subprocess
import uuid
from pathlib import Path

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from pydantic import BaseModel

from . import agents, claude_cli_llm, deep_agent_tools, merge, scene_manager, sequence_manager

app = FastAPI(title="Manim Deep Agent")

# The React dev server (vite) proxies API calls to this backend, but CORS is
# added too so the frontend can also be pointed at this backend directly.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _reconcile_on_startup() -> None:
    scene_manager.reconcile_interrupted()
    merge.reconcile_interrupted()
    _reconcile_chat_jobs_on_startup()


@app.on_event("shutdown")
def _kill_claude_cli_subprocesses_on_shutdown() -> None:
    # Mirrors the startup reconciliation hook above: guarantees no `claude`
    # child process (LLM_PROVIDER=claude_cli) outlives the app, even if a
    # call is still in flight when the server shuts down.
    claude_cli_llm.kill_all_processes()

NAME_RE = re.compile(r"^[a-z0-9_-]+$")


class CreateSceneRequest(BaseModel):
    name: str
    description: str


class SequenceRequest(BaseModel):
    scenes: list[str]


class ChatRequest(BaseModel):
    message: str


class ChatConfirmRequest(BaseModel):
    decision: str  # "approve" | "reject"
    message: str | None = None  # optional reason, shown to the agent on reject


def _validate_name(name: str) -> None:
    if not NAME_RE.match(name):
        raise HTTPException(400, "name must match [a-z0-9_-]+")


def _run_create(name: str, description: str) -> None:
    try:
        scene_manager.create_and_render(name, description)
    except Exception:
        pass  # status.json already records the error


def _run_render(name: str) -> None:
    try:
        scene_manager.render_scene(name)
    except Exception:
        pass


# --- scenes ---------------------------------------------------------------

@app.post("/scenes")
def create_scene(req: CreateSceneRequest, background_tasks: BackgroundTasks):
    _validate_name(req.name)
    background_tasks.add_task(_run_create, req.name, req.description)
    return {"name": req.name, "state": "queued"}


@app.get("/scenes")
def list_scenes():
    return scene_manager.list_scenes()


@app.get("/scenes/{name}")
def get_scene(name: str):
    _validate_name(name)
    status = scene_manager.read_status(name)
    if status.get("state") == "missing":
        raise HTTPException(404, "scene not found")
    return status


@app.delete("/scenes/{name}")
def delete_scene(name: str):
    _validate_name(name)
    if not scene_manager.scene_dir_exists(name):
        raise HTTPException(404, "scene not found")
    # Deleting a scene that's still generating/rendering would rmtree its folder
    # out from under the background task still writing to it — request_cancel()
    # first (killing any live manim subprocess) so it stops before we remove it.
    status = scene_manager.read_status(name)
    if status.get("state") in ("generating", "rendering"):
        scene_manager.request_cancel(name)
    scene_manager.delete_scene(name)
    return {"deleted": name}


@app.post("/scenes/{name}/render")
def rerender_scene(name: str, background_tasks: BackgroundTasks):
    _validate_name(name)
    if not scene_manager.scene_exists(name):
        raise HTTPException(404, "scene not found")
    background_tasks.add_task(_run_render, name)
    return {"name": name, "state": "queued"}


@app.post("/scenes/{name}/cancel")
def cancel_scene(name: str):
    _validate_name(name)
    status = scene_manager.read_status(name)
    if status.get("state") not in ("generating", "rendering"):
        raise HTTPException(400, "scene is not currently generating or rendering")
    scene_manager.request_cancel(name)
    return {"name": name, "state": status["state"], "cancel_requested": True}


@app.get("/scenes/{name}/video")
def get_scene_video(name: str):
    _validate_name(name)
    path = scene_manager.scene_dir(name) / "render.mp4"
    if not path.exists():
        raise HTTPException(404, "no render for this scene yet")
    return FileResponse(path, media_type="video/mp4")


@app.get("/scenes/{name}/thumbnail")
def get_scene_thumbnail(name: str):
    _validate_name(name)
    d = scene_manager.scene_dir(name)
    video = d / "render.mp4"
    if not video.exists():
        raise HTTPException(404, "no render for this scene yet")
    thumb = d / "thumb.jpg"
    if not thumb.exists() or thumb.stat().st_mtime < video.stat().st_mtime:
        result = subprocess.run(
            ["ffmpeg", "-y", "-i", str(video), "-frames:v", "1", "-q:v", "3", str(thumb)],
            capture_output=True, timeout=30,
        )
        if result.returncode != 0 or not thumb.exists():
            raise HTTPException(500, "thumbnail generation failed")
    return FileResponse(thumb, media_type="image/jpeg")


# --- sequences (named, ordered scene groupings) -----------------------------

@app.get("/sequences")
def list_sequences():
    return sequence_manager.list_sequences()


@app.put("/sequences/{name}")
def put_sequence(name: str, req: SequenceRequest):
    _validate_name(name)
    try:
        sequence_manager.set_sequence(name, req.scenes)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"name": name, "scenes": req.scenes}


@app.delete("/sequences/{name}")
def delete_sequence(name: str):
    _validate_name(name)
    sequence_manager.delete_sequence(name)
    return {"deleted": name}


@app.post("/sequences/{name}/play")
def play_sequence(name: str):
    """Render (always fresh — see sequence_manager.render_preview) a gapless
    concatenation of this sequence's scenes for the UI's Play button, and
    return the video URL + its mtime for cache-busting."""
    _validate_name(name)
    try:
        path = sequence_manager.render_preview(name)
    except KeyError:
        raise HTTPException(404, "sequence not found")
    except ValueError as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(500, str(e))
    return {"updated_at": path.stat().st_mtime}


@app.get("/sequences/{name}/preview_video")
def get_sequence_preview_video(name: str):
    _validate_name(name)
    path = sequence_manager.PREVIEWS_DIR / name / "render.mp4"
    if not path.exists():
        raise HTTPException(404, "no preview rendered yet — call POST .../play first")
    return FileResponse(path, media_type="video/mp4")


# --- merges ---------------------------------------------------------------

@app.get("/merges")
def list_merges():
    return merge.list_merges()


@app.get("/merges/{name}/video")
def get_merge_video(name: str):
    _validate_name(name)
    path = merge.merge_dir(name) / "render.mp4"
    if not path.exists():
        raise HTTPException(404, "no merged output for this name yet")
    return FileResponse(path, media_type="video/mp4")


# --- chat (deepagents orchestrator) -----------------------------------------
# Chat needs real tool-calling (list/create/edit/render/merge scenes), unlike
# scene_manager.py's plain codegen agent. The agent blocks until every tool
# call in its plan finishes (can be minutes for scene generation), so it runs
# as a background job the frontend polls, not a synchronous request/response.

_CHAT_SYSTEM_PROMPT = """You manage Manim animation scenes for a user through conversation.

Scenes live under project/scenes/{name}/ as independent, self-contained units — every
scene is generated from a natural-language description, rendered to video, and can be
edited, re-rendered, or deleted.

Sequences are named, ordered groupings of existing scenes — e.g. "trig_functions_demo"
containing [trig_sine, trig_cosine, trig_tangent] in that order. A scene can belong to
any number of sequences (or none). The UI shows each sequence as its own visual group
with a single Play button that plays its scenes back-to-back with no gap, and lets the
user freely add/remove/reorder scenes within it by hand — sequences are a first-class,
user-editable grouping, not just an internal ordering detail. Separately, merge_scenes
bakes scenes into one permanent standalone video file ("Merged Outputs") — use that only
when the user explicitly asks to merge/export, never as a substitute for set_sequence.

Tools available: list_scenes, read_scene, create_scene, edit_scene, render_scene,
delete_scene, list_sequences, set_sequence, delete_sequence, merge_scenes, declare_plan,
task.

Guidelines:
- Always call list_scenes first if you're not sure a scene name the user mentioned
  actually exists, or if the user refers to a scene vaguely (e.g. "the intro one",
  "the robot scene") — resolve it to the exact scene name yourself before acting.
- Use create_scene only for a genuinely new scene. Use edit_scene for changes to an
  existing one — never regenerate a whole scene from scratch when the user asked for
  a small tweak.
- create_scene, edit_scene, render_scene, and merge_scenes are slow (they run an LLM
  generation and/or a real Manim render) and each returns the resulting status —
  check the "state" field for "done" vs "error" and report failures back to the user
  plainly, including the "error" field's message. Don't silently retry more than once.
- A user message can imply multiple steps (e.g. "make an intro scene about X and merge
  it with the outro") — do them in order, don't stop after the first tool call.

Multi-scene plans (parallel generation):
- Figure this out yourself from what the user asked for — there's no special keyword
  for it. If a single request clearly implies exactly ONE new scene, ignore everything
  below and just call create_scene directly, same as always.
- If a single request clearly implies TWO OR MORE new scenes (e.g. "make a 3-part
  animation about X, Y, and Z", "create scenes for each step of..."), do this instead:
  1. Call declare_plan exactly once, listing every new scene you intend to build
     (name, description, operation="create"). Call it before dispatching any work.
  2. Immediately after, in that SAME turn/message — not across separate turns, not
     one at a time — emit one task(description=..., subagent_type="scene_builder")
     call per scene declared in the plan, so they generate concurrently. Never call
     create_scene yourself for a planned scene; that's the scene_builder sub-agent's
     job.
  3. Each task() call returns once that scene's sub-agent reports its final state.
     Once every scene named in the plan has reached a terminal state (done or error),
     call set_sequence(name=<a short, descriptive lowercase_with_underscores slug for
     this group — invent one from what the user asked for>, scenes=<the plan's scene
     names, in a sensible play order>) to group them into one named, playable sequence.
     Do NOT call merge_scenes as part of this — merging into a permanent standalone
     video stays a separate, explicit action the user must ask for later.
  4. Report back to the user which scenes succeeded, which failed (with their error
     messages), and the name of the sequence they were grouped into.
- The same applies outside a multi-scene plan too: whenever a request implies a named,
  playable grouping ("sequence these into...", "make a playlist of...", "group X and Y
  as..."), use set_sequence with a descriptive name rather than leaving scenes ungrouped.
- delete_scene requires human approval before it runs. If it comes back rejected, that
  means the user deliberately said no — do NOT immediately retry the same delete. Stop,
  tell the user plainly that you didn't delete it because they declined (include their
  reason if one was given), and wait for further instruction.
- Keep your final reply short and concrete: what you did, and the resulting state.
"""

# Destructive actions pause for human approval before executing (deepagents'
# interrupt_on), which requires a checkpointer to persist/resume graph state
# across the pause. Only `hy3-free` was confirmed to survive a resume cleanly —
# deepseek-v4-flash-free is a "thinking mode" model whose reasoning_content
# doesn't round-trip through the checkpointer, breaking the follow-up call.
_chat_checkpointer = InMemorySaver()
_chat_agent = None

# Chat job status/steps/reply, persisted to disk so a server restart (e.g.
# uvicorn --reload picking up a scene.py the agent just wrote) doesn't leave
# the frontend polling a job id that 404s forever. Note this only persists
# what the frontend reads back — the LangGraph checkpointer above (the actual
# conversation/graph state a paused or in-flight turn needs to resume) is
# still in-memory and does NOT survive a restart; see
# `_reconcile_chat_jobs_on_startup` below for how a job caught mid-flight by
# a restart is handled instead of resumed.
_CHAT_JOBS_FILE = Path(__file__).resolve().parent.parent / "project" / "chat_jobs.json"


def _load_chat_jobs() -> dict:
    if not _CHAT_JOBS_FILE.exists():
        return {}
    try:
        return json.loads(_CHAT_JOBS_FILE.read_text())
    except (json.JSONDecodeError, OSError):
        return {}


def _save_chat_jobs() -> None:
    _CHAT_JOBS_FILE.parent.mkdir(parents=True, exist_ok=True)
    _CHAT_JOBS_FILE.write_text(json.dumps(_chat_jobs, indent=2, default=str))


def _set_job(job_id: str, **fields) -> None:
    _chat_jobs[job_id] = {**_chat_jobs.get(job_id, {}), **fields}
    _save_chat_jobs()


_chat_jobs: dict[str, dict] = _load_chat_jobs()


def _reconcile_chat_jobs_on_startup() -> None:
    """A job left `running`/`waiting_confirmation` in the persisted file was
    caught mid-flight by a process restart — its checkpointer state is gone,
    so it can never actually resume. Mirrors scene_manager.reconcile_interrupted()
    / merge.reconcile_interrupted() below: mark it as a plain, visible error
    instead of leaving the frontend polling a job that will never move again."""
    changed = False
    for job_id, job in _chat_jobs.items():
        if job.get("status") in ("running", "waiting_confirmation"):
            job["status"] = "error"
            job["reply"] = "Interrupted by a server restart before this turn finished."
            job["pending_actions"] = None
            changed = True
    if changed:
        _save_chat_jobs()


def _get_chat_agent():
    global _chat_agent
    if _chat_agent is None:
        _chat_agent = agents.build_agent(
            _CHAT_SYSTEM_PROMPT,
            tools=deep_agent_tools.ALL_TOOLS,
            model="hy3-free",
            interrupt_on={"delete_scene": True},
            checkpointer=_chat_checkpointer,
            subagents=[deep_agent_tools.SCENE_BUILDER_SUBAGENT],
        )
    return _chat_agent


def _extract_steps(messages: list) -> list[dict]:
    """Turn the raw message list into a readable trace of what the agent has
    done so far this turn, for the frontend to show as live progress."""
    steps = []
    for m in messages:
        if isinstance(m, HumanMessage):
            continue
        if isinstance(m, AIMessage) and m.tool_calls:
            for tc in m.tool_calls:
                steps.append({"type": "tool_call", "tool": tc["name"], "args": tc["args"]})
        elif isinstance(m, ToolMessage):
            steps.append({"type": "tool_result", "tool": m.name, "result": str(m.content)[:300]})
    return steps


def _continue_chat_job(job_id: str, input_, config: dict) -> None:
    try:
        agent = _get_chat_agent()
        last_chunk = {}
        for chunk in agent.stream(input_, config=config, stream_mode="values"):
            last_chunk = chunk
            _set_job(job_id, status="running", steps=_extract_steps(chunk.get("messages", [])))

        interrupt = last_chunk.get("__interrupt__")
        if interrupt:
            # The agent may batch several destructive tool calls into one turn
            # (e.g. deleting 3 scenes at once) — interrupt_on pauses ALL of
            # them together and expects one decision back per action, in the
            # same order. Surface the whole list so confirm_chat_job can
            # resume with a matching decision per action instead of just one.
            actions = interrupt[0].value["action_requests"]
            _set_job(job_id, status="waiting_confirmation", pending_actions=actions)
        else:
            reply = last_chunk["messages"][-1].content
            _set_job(job_id, status="done", reply=reply)
    except Exception as e:
        _set_job(job_id, status="error", reply=f"agent error: {e}")


@app.post("/chat")
def post_chat(req: ChatRequest, background_tasks: BackgroundTasks):
    job_id = str(uuid.uuid4())
    _set_job(job_id, status="running", reply=None, steps=[], pending_actions=None)
    config = {"configurable": {"thread_id": job_id}}
    background_tasks.add_task(
        _continue_chat_job, job_id, {"messages": [{"role": "user", "content": req.message}]}, config
    )
    return {"job_id": job_id, "status": "running"}


@app.get("/chat/{job_id}")
def get_chat_job(job_id: str):
    job = _chat_jobs.get(job_id)
    if job is None:
        raise HTTPException(404, "no such chat job")
    return job


@app.post("/chat/{job_id}/confirm")
def confirm_chat_job(job_id: str, req: ChatConfirmRequest, background_tasks: BackgroundTasks):
    job = _chat_jobs.get(job_id)
    if job is None or job.get("status") != "waiting_confirmation":
        raise HTTPException(400, "no pending confirmation for this chat job")
    if req.decision not in ("approve", "reject"):
        raise HTTPException(400, "decision must be 'approve' or 'reject'")

    decision = {"type": req.decision}
    if req.decision == "reject" and req.message:
        decision["message"] = req.message

    # One decision is required per hanging tool call, in the same order they
    # were requested (see _continue_chat_job) — a single UI action here
    # applies that same decision (approve-all / reject-all) to every pending
    # action in the batch, so the count always matches what the graph expects.
    pending_count = len(job.get("pending_actions") or [])
    decisions = [decision] * max(pending_count, 1)

    config = {"configurable": {"thread_id": job_id}}
    _set_job(job_id, status="running", pending_actions=None)
    background_tasks.add_task(_continue_chat_job, job_id, Command(resume={"decisions": decisions}), config)
    return {"status": "running"}


"""HTTP-seam tests for issue 02 (parallel scene-plan generation).

These drive the real chat agent through POST /chat + GET /chat/{job_id} — the
same seam the frontend uses — against the real model provider (OpenCode Zen)
and real scene_manager generation/render pipeline. No mocking of the LLM or
the Manim render: see .scratch/parallel-scene-generation/spec.md's Testing
Decisions for why (this is the first automated test seam in the repo).

Because of that, these tests are slow (real LLM calls + real `manim` renders)
and their prompts are engineered to keep scenes trivial to render quickly.
"""
from __future__ import annotations

import shutil
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app import scene_manager, sequence_manager, server

client = TestClient(server.app)


@pytest.fixture(autouse=True)
def _restore_sequences_file():
    """Both tests call/trigger set_sequence, which overwrites the real
    project/sequences.json. Snapshot and restore it so running these tests
    doesn't leave the repo's actual sequences pointing at deleted test scenes."""
    path = sequence_manager.SEQUENCES_FILE
    original = path.read_text() if path.exists() else None
    try:
        yield
    finally:
        if original is not None:
            path.write_text(original)
        elif path.exists():
            path.unlink()

TERMINAL_STATES = {"done", "error"}
POLL_TIMEOUT_S = 900  # real LLM generation + real manim renders; generous ceiling
POLL_INTERVAL_S = 2


def _unique(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:8]}"


def _cleanup_scene(name: str) -> None:
    if scene_manager.scene_dir(name).exists():
        shutil.rmtree(scene_manager.scene_dir(name))


def _post_chat(message: str) -> str:
    resp = client.post("/chat", json={"message": message})
    assert resp.status_code == 200
    return resp.json()["job_id"]


def _poll_chat_job(job_id: str) -> dict:
    """Poll GET /chat/{job_id} until it leaves the running state (or times out).

    Note: FastAPI's TestClient runs BackgroundTasks to completion before the
    triggering request (POST /chat) even returns, so in practice the job is
    already terminal by the time we get here. We still poll through the real
    GET endpoint — the same interface the frontend uses — rather than assuming
    that implementation detail.
    """
    deadline = time.time() + POLL_TIMEOUT_S
    job = None
    while time.time() < deadline:
        resp = client.get(f"/chat/{job_id}")
        assert resp.status_code == 200
        job = resp.json()
        if job["status"] in ("done", "error", "waiting_confirmation"):
            return job
        time.sleep(POLL_INTERVAL_S)
    raise AssertionError(f"chat job {job_id} did not finish within {POLL_TIMEOUT_S}s: {job}")


def _tool_call_turns(steps: list[dict]) -> list[list[dict]]:
    """Group a job's step trace into "turns": consecutive runs of tool_call
    entries with no tool_result in between. All tool_calls emitted by the
    orchestrator in a single AIMessage (i.e. a single LLM turn) land in
    _extract_steps consecutively, before any of their corresponding
    tool_result entries appear — so a run of >=2 tool_calls in a row is
    direct evidence the model emitted multiple tool calls in one completion,
    not one-at-a-time across separate turns.
    """
    turns: list[list[dict]] = []
    current: list[dict] = []
    for step in steps:
        if step["type"] == "tool_call":
            current.append(step)
        else:
            if current:
                turns.append(current)
                current = []
    if current:
        turns.append(current)
    return turns


def _find_declare_plan_step(steps: list[dict]) -> dict | None:
    for step in steps:
        if step["type"] == "tool_call" and step["tool"] == "declare_plan":
            return step
    return None


def test_multi_scene_prompt_declares_plan_and_dispatches_in_parallel():
    a, b, c = _unique("par_a"), _unique("par_b"), _unique("par_c")
    try:
        message = (
            "I need three brand new, independent scenes, all created in this one request:\n"
            f"1. A scene named exactly '{a}': a single red circle that fades in and stays still.\n"
            f"2. A scene named exactly '{b}': a single blue square that fades in and stays still.\n"
            f"3. A scene named exactly '{c}': a single yellow triangle that fades in and stays still.\n"
            "Use exactly those three scene names, unmodified. Once all three are done, "
            "sequence them in that order. Do not merge them into a single video."
        )
        job_id = _post_chat(message)
        job = _poll_chat_job(job_id)
        steps = job["steps"]

        # 1. declare_plan step listing >=2 scenes with operation: create.
        plan_step = _find_declare_plan_step(steps)
        assert plan_step is not None, f"no declare_plan step in trace: {steps}"
        planned_scenes = plan_step["args"]["scenes"]
        assert len(planned_scenes) >= 2
        assert all(s["operation"] == "create" for s in planned_scenes)
        planned_names = {s["name"] for s in planned_scenes}
        assert {a, b, c} <= planned_names

        # 2. multiple task(subagent_type="scene_builder") calls attributable to the
        #    same orchestrator turn (parallel dispatch, not serialized turns).
        turns = _tool_call_turns(steps)
        scene_builder_turns = [
            [s for s in turn if s["tool"] == "task" and s["args"].get("subagent_type") == "scene_builder"]
            for turn in turns
        ]
        best = max(scene_builder_turns, key=len, default=[])
        assert len(best) >= 2, f"no single turn dispatched >=2 scene_builder task calls: {steps}"

        # 3. every planned scene reaches a terminal state.
        for name in (a, b, c):
            status = scene_manager.read_status(name)
            assert status.get("state") in TERMINAL_STATES, f"{name} not terminal: {status}"

        # 4. the three scenes were grouped into a named sequence together (the
        #    model invents the sequence's name itself, so check by membership
        #    across all sequences rather than a known name).
        sequences = sequence_manager.list_sequences()
        all_sequenced = {n for seq in sequences for n in seq["scenes"]}
        assert {a, b, c} <= all_sequenced, f"not all planned scenes ended up in a sequence: {sequences}"

        # 5. merge_scenes never invoked.
        assert not any(s["type"] == "tool_call" and s["tool"] == "merge_scenes" for s in steps)
    finally:
        for name in (a, b, c):
            _cleanup_scene(name)


def test_single_scene_prompt_has_no_declare_plan_step():
    name = _unique("single")
    try:
        message = (
            f"Create exactly one new scene named exactly '{name}': a single green "
            "circle that fades in and stays still. That's the only scene I want."
        )
        job_id = _post_chat(message)
        job = _poll_chat_job(job_id)
        steps = job["steps"]

        assert _find_declare_plan_step(steps) is None, f"unexpected declare_plan step: {steps}"

        status = scene_manager.read_status(name)
        assert status.get("state") in TERMINAL_STATES, f"{name} not terminal: {status}"
    finally:
        _cleanup_scene(name)

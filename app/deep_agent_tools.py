"""LangChain tools exposing our scene pipeline to the deepagents orchestrator
(project_spec.md #9's proposed tool schema). Each tool is a thin wrapper around
the already-tested scene_manager/sequence_manager/merge modules — the deep
agent owns planning and tool selection, not the underlying validate/render logic.
"""
from __future__ import annotations

from typing import Literal

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from . import merge, scene_manager, sequence_manager


@tool
def list_scenes() -> list[dict]:
    """List all scenes with their name, state (pending/generating/rendering/done/error),
    description, and whether the render is stale (source edited since last render)."""
    return scene_manager.list_scenes()


@tool
def read_scene(name: str) -> str:
    """Read the full Manim source code of an existing scene by name."""
    path = scene_manager.scene_dir(name) / "scene.py"
    if not path.exists():
        return f"error: no scene named {name!r}"
    return path.read_text()


@tool
def create_scene(name: str, description: str) -> dict:
    """Create a brand new scene: generates Manim source from a natural-language
    description, validates it, and renders it to video. `name` must be a new,
    lowercase_with_underscores slug that doesn't already exist. This call blocks
    until generation+render finishes (or fails after internal retries) — can take
    up to a couple of minutes."""
    try:
        scene_manager.create_and_render(name, description)
    except Exception as e:
        return scene_manager.read_status(name) | {"tool_error": str(e)}
    return scene_manager.read_status(name)


@tool
def edit_scene(name: str, instruction: str) -> dict:
    """Apply a natural-language change to an EXISTING scene's Manim source, then
    re-render it. Use this instead of create_scene when the scene already exists.
    Blocks until edit+render finishes or fails."""
    try:
        scene_manager.edit_and_render(name, instruction)
    except Exception as e:
        return scene_manager.read_status(name) | {"tool_error": str(e)}
    return scene_manager.read_status(name)


@tool
def render_scene(name: str) -> dict:
    """Re-render an existing scene's current scene.py as-is (no code changes).
    Use this to refresh a stale render, or retry a render that failed for a
    transient reason."""
    try:
        scene_manager.render_scene(name)
    except Exception as e:
        return scene_manager.read_status(name) | {"tool_error": str(e)}
    return scene_manager.read_status(name)


@tool
def delete_scene(name: str) -> str:
    """Permanently delete a scene and its render."""
    if not scene_manager.scene_dir_exists(name):
        return f"error: no scene named {name!r}"
    scene_manager.delete_scene(name)
    return f"deleted {name!r}"


@tool
def list_sequences() -> list[dict]:
    """List all named sequences (ordered scene groupings), each as
    {"name": ..., "scenes": [...]}. A scene can appear in zero, one, or several
    sequences."""
    return sequence_manager.list_sequences()


@tool
def set_sequence(name: str, scenes: list[str]) -> dict:
    """Create a new named sequence, or replace an existing one's scene list/order
    entirely, from existing scene names. `name` is a lowercase_with_underscores slug
    — pick something descriptive of what the group is (e.g. "trig_functions_demo").
    The UI shows each sequence as its own group with a Play button that plays its
    scenes back-to-back with no gap."""
    sequence_manager.set_sequence(name, scenes)
    return {"name": name, "scenes": scenes}


@tool
def delete_sequence(name: str) -> str:
    """Delete a named sequence grouping. Does not delete the scenes themselves."""
    sequence_manager.delete_sequence(name)
    return f"deleted sequence {name!r}"


class PlannedScene(BaseModel):
    """One scene within a declared multi-scene plan."""

    name: str = Field(description="lowercase_with_underscores slug for the scene")
    description: str = Field(description="natural-language description of what the scene should contain")
    operation: Literal["create", "edit"] = Field(
        description="'create' for a brand new scene, 'edit' for a change to an existing one. "
        "Only 'create' is acted on by execution logic right now; 'edit' is accepted for "
        "forward-compatibility but not yet wired to any behavior."
    )


@tool
def declare_plan(scenes: list[PlannedScene]) -> dict:
    """Register a multi-scene execution plan for observability, before dispatching one
    parallel sub-agent per scene. Call this exactly once, and only when a single user
    request implies TWO OR MORE new scenes — for exactly one new scene, skip this
    entirely and call create_scene directly as usual. This tool does not create,
    generate, or render anything itself; it only records the plan (so the frontend and
    the step trace can show it as progress) before you dispatch `task(...)` calls, one
    per declared scene, in the same turn."""
    return {"scenes": [s.model_dump() for s in scenes], "count": len(scenes)}


@tool
def merge_scenes(names: list[str], output_name: str) -> dict:
    """Concatenate multiple already-rendered scenes (in the given order) into one
    merged output video via ffmpeg. All named scenes must already be rendered
    (state == "done"). Blocks until the merge finishes or fails."""
    try:
        merge.merge_scenes(names, output_name)
    except Exception as e:
        return merge.read_status(output_name) | {"tool_error": str(e)}
    return merge.read_status(output_name)


ALL_TOOLS = [
    list_scenes,
    read_scene,
    create_scene,
    edit_scene,
    render_scene,
    delete_scene,
    list_sequences,
    set_sequence,
    delete_sequence,
    merge_scenes,
    declare_plan,
]

# Sub-agent dispatched in parallel (one per scene) by the chat orchestrator once it has
# declared a multi-scene plan via `declare_plan`. Deliberately scoped to exactly one
# tool — it has no way to see or touch other scenes, the sequence, or merges; it just
# reuses scene_manager's existing generation/render/self-correction loop for its one
# scene. No `model` key is set here, so deepagents falls back to the parent chat
# agent's already-resolved model (see deepagents.graph.create_deep_agent), keeping this
# routed through the same agents.py/zen_llm.py provider boundary as everything else.
SCENE_BUILDER_SUBAGENT = {
    "name": "scene_builder",
    "description": (
        "Builds exactly one brand-new scene from a name and natural-language "
        "description. Use one task() call per scene in a declared plan — never ask "
        "this sub-agent to build more than one scene per call."
    ),
    "system_prompt": (
        "You build exactly one Manim scene per invocation. Call create_scene exactly "
        "once with the name and description you were given, then report back its "
        "resulting state (done/error) and, on error, the error message. Do not call "
        "create_scene more than once, and do not attempt anything else."
    ),
    "tools": [create_scene],
}

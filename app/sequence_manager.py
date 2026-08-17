"""project/sequences.json: named, ordered groupings of scenes ("sequences") —
independent of scene creation order (project_spec.md #4), and independent of
each other (a scene can belong to zero, one, or several sequences).

Each sequence is metadata only (a name + an ordered list of scene names) —
not a rendered artifact — so creating one, or freely adding/removing/
reordering its scenes, is instant and has nothing to re-render. Actually
*playing* a sequence gaplessly does need a real concatenated video file
(browser-side clip-switching always has a load/buffer gap between videos);
render_preview() produces that on demand via the same ffmpeg stream-copy
concat merge.py uses for permanent "Merged Outputs", but into a separate,
UI-invisible directory (project/sequence_previews/) so clicking Play doesn't
also spam the Merged Outputs list — and it's always re-rendered fresh on
each Play rather than cached, since stream-copy concat is fast enough
(no re-encode) that staleness tracking isn't worth the complexity.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import merge, scene_manager
from .scene_manager import PROJECT_ROOT, SEQUENCE_FILE

SEQUENCES_FILE = PROJECT_ROOT / "sequences.json"
PREVIEWS_DIR = PROJECT_ROOT / "sequence_previews"


def _read_all() -> dict[str, list[str]]:
    if not SEQUENCES_FILE.exists():
        # One-time migration: this file replaces the old single-sequence.json
        # model. If a legacy sequence.json exists and hasn't been migrated
        # yet, carry its order forward as one named sequence rather than
        # silently discarding it.
        if SEQUENCE_FILE.exists():
            order = json.loads(SEQUENCE_FILE.read_text()).get("order", [])
            if order:
                _write_all({"sequence_1": order})
        else:
            return {}
    if not SEQUENCES_FILE.exists():
        return {}
    return json.loads(SEQUENCES_FILE.read_text())


def _write_all(data: dict[str, list[str]]) -> None:
    PROJECT_ROOT.mkdir(parents=True, exist_ok=True)
    SEQUENCES_FILE.write_text(json.dumps(data, indent=2))


def list_sequences() -> list[dict]:
    """All named sequences, each with its scene list filtered down to scenes
    that still exist (a deleted scene silently drops out of any sequence it
    was part of, same as the old single-sequence behavior)."""
    existing = {s["name"] for s in scene_manager.list_scenes()}
    return [
        {"name": name, "scenes": [n for n in order if n in existing]}
        for name, order in _read_all().items()
    ]


def get_sequence(name: str) -> list[str]:
    data = _read_all()
    if name not in data:
        raise KeyError(name)
    existing = {s["name"] for s in scene_manager.list_scenes()}
    return [n for n in data[name] if n in existing]


def set_sequence(name: str, scenes: list[str]) -> None:
    """Create a new sequence, or replace an existing one's scene list/order
    entirely — the one operation that covers create, reorder, add-scene, and
    remove-scene, since the caller always sends the full desired list."""
    existing = {s["name"] for s in scene_manager.list_scenes()}
    unknown = [n for n in scenes if n not in existing]
    if unknown:
        raise ValueError(f"unknown scene(s): {', '.join(unknown)}")
    data = _read_all()
    data[name] = scenes
    _write_all(data)


def delete_sequence(name: str) -> None:
    """Delete the named grouping. Does not touch the scenes themselves."""
    data = _read_all()
    data.pop(name, None)
    _write_all(data)


def render_preview(name: str) -> Path:
    """Concatenate a sequence's scenes (in order) into one gapless video for
    the UI's Play button. Always re-renders fresh — see module docstring."""
    scenes = get_sequence(name)
    if not scenes:
        raise ValueError(f"sequence {name!r} has no scenes to play")
    not_rendered = [n for n in scenes if scene_manager.read_status(n).get("state") != "done"]
    if not_rendered:
        raise ValueError(f"scene(s) not rendered yet: {', '.join(not_rendered)}")

    clips = [scene_manager.scene_dir(n) / "render.mp4" for n in scenes]
    out_path = PREVIEWS_DIR / name / "render.mp4"
    merge.concat_clips(clips, out_path)
    return out_path

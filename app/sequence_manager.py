"""project/sequence.json: play order, independent of scene creation order (project_spec.md #4)."""
from __future__ import annotations

import json

from . import scene_manager
from .scene_manager import PROJECT_ROOT, SEQUENCE_FILE


def get_sequence() -> list[str]:
    if not SEQUENCE_FILE.exists():
        return [s["name"] for s in scene_manager.list_scenes()]
    order = json.loads(SEQUENCE_FILE.read_text()).get("order", [])
    existing = {s["name"] for s in scene_manager.list_scenes()}
    return [name for name in order if name in existing]


def set_sequence(names: list[str]) -> None:
    existing = {s["name"] for s in scene_manager.list_scenes()}
    unknown = [n for n in names if n not in existing]
    if unknown:
        raise ValueError(f"unknown scene(s): {', '.join(unknown)}")
    PROJECT_ROOT.mkdir(parents=True, exist_ok=True)
    SEQUENCE_FILE.write_text(json.dumps({"order": names}, indent=2))

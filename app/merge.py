"""Merge multiple rendered scenes into one video via ffmpeg concat (project_spec.md #5/#6)."""
from __future__ import annotations

import json
import subprocess
import tempfile
import time
from pathlib import Path

from . import scene_manager
from .scene_manager import PROJECT_ROOT

MERGES_DIR = PROJECT_ROOT / "merges"


def merge_dir(name: str) -> Path:
    return MERGES_DIR / name


def _write_status(name: str, **fields) -> None:
    d = merge_dir(name)
    d.mkdir(parents=True, exist_ok=True)
    status_path = d / "status.json"
    status = json.loads(status_path.read_text()) if status_path.exists() else {}
    status.update(fields)
    status["updated_at"] = time.time()
    status_path.write_text(json.dumps(status, indent=2))


def read_status(name: str) -> dict:
    status_path = merge_dir(name) / "status.json"
    if not status_path.exists():
        return {"state": "missing"}
    return json.loads(status_path.read_text())


def reconcile_interrupted() -> list[str]:
    """See scene_manager.reconcile_interrupted — same failure mode applies to merges."""
    reset = []
    for status in list_merges():
        if status.get("state") == "rendering":
            _write_status(status["name"], state="error", error="interrupted: server restarted while this was in progress")
            reset.append(status["name"])
    return reset


def list_merges() -> list[dict]:
    if not MERGES_DIR.exists():
        return []
    out = []
    for d in sorted(MERGES_DIR.iterdir()):
        if d.is_dir():
            status = read_status(d.name)
            status["name"] = d.name
            out.append(status)
    return out


def concat_clips(clips: list[Path], out_path: Path) -> None:
    """Stream-copy concat (no re-encode, so it's fast — sub-second even for
    several clips) of already-rendered scene videos into one file at
    `out_path`. Raises RuntimeError with ffmpeg's stderr on failure. Shared by
    merge_scenes (permanent, named "Merged Outputs") and
    sequence_manager.render_preview (ephemeral, re-rendered on every Play
    click) — same mechanism, different lifecycle/visibility."""
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False) as f:
        for clip in clips:
            f.write(f"file '{clip.resolve()}'\n")
        filelist = f.name

    out_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", filelist, "-c", "copy", str(out_path)],
        capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr[-4000:])


def merge_scenes(names: list[str], output_name: str) -> Path:
    _write_status(output_name, state="rendering", scenes=names, error=None)

    missing = [n for n in names if not scene_manager.scene_exists(n)]
    if missing:
        _write_status(output_name, state="error", error=f"unknown scene(s): {', '.join(missing)}")
        raise ValueError(f"unknown scene(s): {', '.join(missing)}")

    not_rendered = [n for n in names if scene_manager.read_status(n).get("state") != "done"]
    if not_rendered:
        err = f"scene(s) not rendered yet: {', '.join(not_rendered)}"
        _write_status(output_name, state="error", error=err)
        raise ValueError(err)

    clips = [scene_manager.scene_dir(n) / "render.mp4" for n in names]
    out_path = merge_dir(output_name) / "render.mp4"

    try:
        concat_clips(clips, out_path)
    except RuntimeError as e:
        _write_status(output_name, state="error", error=str(e))
        raise

    _write_status(output_name, state="done", error=None)
    return out_path

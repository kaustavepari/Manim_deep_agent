"""File-system-first scene pipeline (project_spec.md #1, #4, #7, #8).

Each scene is an independent folder under project/scenes/{name}/:
  scene.py     - self-contained Manim source (only manim/numpy/stdlib, no shared refs)
  render.mp4   - last successful render
  status.json  - {state, description, source_hash, rendered_hash, error, updated_at}

Change detection (#7): render is considered stale when source_hash != rendered_hash.
"""
from __future__ import annotations

import ast
import hashlib
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import agents
from .validation import ScopeViolation, validate_scene_source

PROJECT_ROOT = Path(__file__).resolve().parent.parent / "project"
SCENES_DIR = PROJECT_ROOT / "scenes"
SEQUENCE_FILE = PROJECT_ROOT / "sequence.json"

SCENE_CLASS_NAME = "GeneratedScene"
MAX_GENERATION_ATTEMPTS = 3
MAX_RENDER_FIX_ATTEMPTS = 2

_CODEGEN_SYSTEM_PROMPT = """You are a pure text/code generation engine invoked programmatically.
You have no tools worth using for this task — never call a file, todo, or task tool.
Respond with exactly what was asked for and nothing else: no preamble, no explanation,
no markdown fences unless explicitly requested, no tool calls. Just reply directly with
the requested text as your message.
"""

_codegen_agent = None


def _generate(prompt: str) -> str:
    global _codegen_agent
    if _codegen_agent is None:
        _codegen_agent = agents.build_agent(_CODEGEN_SYSTEM_PROMPT)
    return agents.run_agent(_codegen_agent, prompt)

# Injected into every scene by the orchestrator (not left to the LLM to invent),
# so visual identity stays consistent across fully isolated scenes.
STYLE_HEADER = '''\
# --- shared style, duplicated per scene by design (project_spec.md #8) ---
BACKGROUND_COLOR = "#1e1e2e"
PRIMARY_COLOR = "#89b4fa"
ACCENT_COLOR = "#f9e2af"
TEXT_COLOR = "#cdd6f4"
# --- end shared style ---

'''

GENERATION_PROMPT_TEMPLATE = """You write self-contained Manim Community (ManimCE) scene scripts.

Task: write a Manim scene for this description:
\"\"\"{description}\"\"\"

Hard constraints (violating these gets the output rejected and regenerated):
- Output ONLY raw Python source. No markdown fences, no commentary before or after.
- The only imports allowed are: `manim`, `numpy`, and Python standard library modules.
  No relative imports, no local file reads, no filesystem access of any kind.
- Do not call open(...) or read any file. The scene must be fully self-contained.
- Define exactly one class named `{class_name}` that subclasses `Scene`.
- Do NOT define BACKGROUND_COLOR / PRIMARY_COLOR / ACCENT_COLOR / TEXT_COLOR yourself —
  they are already defined above your code as:
    BACKGROUND_COLOR = "#1e1e2e"
    PRIMARY_COLOR = "#89b4fa"
    ACCENT_COLOR = "#f9e2af"
    TEXT_COLOR = "#cdd6f4"
  Use these existing names in your construct() method (e.g. self.camera.background_color = BACKGROUND_COLOR).
- Do not use Tex or MathTex (no LaTeX installed) — use Text(...) for any on-screen text.
- Keep the animation short (a few seconds of play() calls) and correct ManimCE 0.21 API.
{retry_context}
"""

EDIT_PROMPT_TEMPLATE = """You are editing an existing self-contained Manim Community (ManimCE) scene.

Current scene.py:
---
{current_code}
---

Requested change: \"\"\"{instruction}\"\"\"

Apply the requested change and output the FULL updated scene.py (the whole file, including
the shared style block at the top, unchanged unless the request specifically asks to change colors).

Hard constraints (violating these gets the output rejected and regenerated):
- Output ONLY raw Python source. No markdown fences, no commentary before or after.
- The only imports allowed are: `manim`, `numpy`, and Python standard library modules.
  No relative imports, no local file reads, no filesystem access of any kind.
- Do not call open(...) or read any file.
- Keep exactly one class named `{class_name}` that subclasses `Scene`.
- Do not use Tex or MathTex (no LaTeX installed) — use Text(...) for any on-screen text.
{retry_context}
"""

RENDER_FIX_TEMPLATE = """The Manim scene below failed to render. Fix it and output ONLY the corrected
raw Python source (no markdown fences, no commentary), keeping the same constraints:
only manim/numpy/stdlib imports, no file access, one class named `{class_name}(Scene)`,
use the existing BACKGROUND_COLOR/PRIMARY_COLOR/ACCENT_COLOR/TEXT_COLOR names (don't redefine them),
no Tex/MathTex.

--- scene.py ---
{code}

--- render error ---
{error}
"""

FENCE_RE = re.compile(r"^```[a-zA-Z]*\n|\n```$", re.MULTILINE)


def _strip_fences(text: str) -> str:
    return FENCE_RE.sub("", text).strip()


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def scene_dir(name: str) -> Path:
    return SCENES_DIR / name


def _write_status(name: str, **fields) -> None:
    d = scene_dir(name)
    d.mkdir(parents=True, exist_ok=True)
    status_path = d / "status.json"
    status = {}
    if status_path.exists():
        status = json.loads(status_path.read_text())
    status.update(fields)
    status["updated_at"] = time.time()
    status_path.write_text(json.dumps(status, indent=2))


def read_status(name: str) -> dict:
    status_path = scene_dir(name) / "status.json"
    if not status_path.exists():
        return {"state": "missing"}
    return json.loads(status_path.read_text())


def _with_stale_flag(status: dict) -> dict:
    status["stale"] = status.get("state") == "done" and status.get("source_hash") != status.get("rendered_hash")
    return status


def list_scenes() -> list[dict]:
    if not SCENES_DIR.exists():
        return []
    out = []
    for d in sorted(SCENES_DIR.iterdir()):
        if d.is_dir():
            status = read_status(d.name)
            status["name"] = d.name
            out.append(_with_stale_flag(status))
    return out


def scene_exists(name: str) -> bool:
    return (scene_dir(name) / "scene.py").exists()


def reconcile_interrupted() -> list[str]:
    """Background generation/render tasks run as in-process threads — a server
    restart kills them without ever writing an error state, leaving status.json
    stuck on "generating"/"rendering" forever with no signal anything failed.
    Call this once at server startup to sweep those into an explicit error
    state instead of a silent hang. Returns the names that were reset."""
    reset = []
    for status in list_scenes():
        if status.get("state") in ("generating", "rendering"):
            _write_status(status["name"], state="error", error="interrupted: server restarted while this was in progress")
            reset.append(status["name"])
    return reset


def delete_scene(name: str) -> None:
    d = scene_dir(name)
    if d.exists():
        shutil.rmtree(d)


def _validate_full(name: str, code: str) -> None:
    validate_scene_source(code)
    tree = ast.parse(code)
    found = any(
        isinstance(n, ast.ClassDef)
        and n.name == SCENE_CLASS_NAME
        and any(isinstance(b, ast.Name) and b.id == "Scene" for b in n.bases)
        for n in tree.body
    )
    if not found:
        raise ScopeViolation(f"scene.py must define exactly one class `{SCENE_CLASS_NAME}(Scene)`")


def generate_scene(name: str, description: str) -> None:
    """Generate scene.py for `name` from a natural-language description, with
    self-correction: on validation failure, feed the error back and retry."""
    _write_status(name, state="generating", description=description, error=None)

    retry_context = ""
    last_error = None
    for attempt in range(1, MAX_GENERATION_ATTEMPTS + 1):
        prompt = GENERATION_PROMPT_TEMPLATE.format(
            description=description, class_name=SCENE_CLASS_NAME, retry_context=retry_context
        )
        raw = _generate(prompt)
        body = _strip_fences(raw)
        full_source = STYLE_HEADER + body
        try:
            _validate_full(name, full_source)
        except ScopeViolation as e:
            last_error = str(e)
            retry_context = f"\nYour previous attempt was rejected: {last_error}\nFix it.\n"
            continue
        except SyntaxError as e:
            last_error = f"syntax error: {e}"
            retry_context = f"\nYour previous attempt had a syntax error: {last_error}\nFix it.\n"
            continue

        scene_dir(name).mkdir(parents=True, exist_ok=True)
        (scene_dir(name) / "scene.py").write_text(full_source)
        _write_status(name, state="pending", source_hash=_sha256(full_source), error=None)
        return

    _write_status(name, state="error", error=f"generation failed after {MAX_GENERATION_ATTEMPTS} attempts: {last_error}")
    raise ScopeViolation(last_error or "generation failed")


def edit_scene(name: str, instruction: str) -> None:
    """Apply a natural-language edit to an existing scene.py, with the same
    validate/retry self-correction as generate_scene. Leaves the old render.mp4
    in place (now stale — source_hash != rendered_hash) until re-rendered.

    The stored `description` is not regenerated by an LLM — it's a plain,
    append-only log of the original creation prompt plus every edit
    instruction applied since, so it keeps reflecting the scene's full history
    instead of freezing at the original creation prompt."""
    scene_path = scene_dir(name) / "scene.py"
    if not scene_path.exists():
        raise FileNotFoundError(f"no scene.py for scene {name!r}")
    current_code = scene_path.read_text()

    prior_description = read_status(name).get("description") or ""
    new_description = f"{prior_description}\n\nEdit: {instruction}" if prior_description else instruction

    _write_status(name, state="generating", description=new_description, error=None)

    retry_context = ""
    last_error = None
    for attempt in range(1, MAX_GENERATION_ATTEMPTS + 1):
        prompt = EDIT_PROMPT_TEMPLATE.format(
            current_code=current_code, instruction=instruction,
            class_name=SCENE_CLASS_NAME, retry_context=retry_context,
        )
        raw = _generate(prompt)
        body = _strip_fences(raw)
        full_source = body if body.startswith("# --- shared style") else STYLE_HEADER + body
        try:
            _validate_full(name, full_source)
        except (ScopeViolation, SyntaxError) as e:
            last_error = str(e)
            retry_context = f"\nYour previous attempt was rejected: {last_error}\nFix it.\n"
            continue

        scene_path.write_text(full_source)
        _write_status(name, state="pending", source_hash=_sha256(full_source), error=None)
        return

    _write_status(name, state="error", error=f"edit failed after {MAX_GENERATION_ATTEMPTS} attempts: {last_error}")
    raise ScopeViolation(last_error or "edit failed")


def edit_and_render(name: str, instruction: str) -> Path:
    edit_scene(name, instruction)
    return render_scene(name)


def render_scene(name: str) -> Path:
    """Render scene.py to render.mp4, self-correcting on render errors."""
    d = scene_dir(name)
    scene_path = d / "scene.py"
    if not scene_path.exists():
        raise FileNotFoundError(f"no scene.py for scene {name!r}")

    code = scene_path.read_text()
    _write_status(name, state="rendering", error=None)

    last_error = None
    for attempt in range(1, MAX_RENDER_FIX_ATTEMPTS + 2):  # first try + N fix attempts
        result = _run_manim(scene_path, d)
        if result.returncode == 0:
            output = _find_rendered_mp4(d)
            final = d / "render.mp4"
            shutil.copyfile(output, final)
            _write_status(name, state="done", rendered_hash=_sha256(code), error=None)
            return final

        last_error = (result.stderr or result.stdout)[-4000:]
        if attempt > MAX_RENDER_FIX_ATTEMPTS:
            break

        fix_prompt = RENDER_FIX_TEMPLATE.format(class_name=SCENE_CLASS_NAME, code=code, error=last_error)
        raw = _generate(fix_prompt)
        body = _strip_fences(raw)
        candidate = STYLE_HEADER + body
        try:
            _validate_full(name, candidate)
        except (ScopeViolation, SyntaxError) as e:
            last_error = f"{last_error}\n(fix attempt also invalid: {e})"
            continue
        code = candidate
        scene_path.write_text(code)
        _write_status(name, source_hash=_sha256(code))

    _write_status(name, state="error", error=f"render failed after retries: {last_error}")
    raise RuntimeError(last_error)


def _run_manim(scene_path: Path, workdir: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["manim", "-ql", "--disable_caching", "--media_dir", str(workdir / "media"),
         str(scene_path), SCENE_CLASS_NAME],
        cwd=workdir, capture_output=True, text=True, timeout=180,
    )


def _find_rendered_mp4(workdir: Path) -> Path:
    matches = list((workdir / "media").rglob(f"{SCENE_CLASS_NAME}.mp4"))
    if not matches:
        raise FileNotFoundError("manim reported success but no output mp4 was found")
    return matches[0]


def is_stale(name: str) -> bool:
    status = read_status(name)
    return status.get("state") == "done" and status.get("source_hash") != status.get("rendered_hash")


def create_and_render(name: str, description: str) -> Path:
    generate_scene(name, description)
    return render_scene(name)

"""Static validation enforcing strict scene isolation (project_spec.md #8).

A generated scene.py may only import manim / numpy / stdlib, and must not read
files from outside its own scene folder. Violations are rejected, not silently
allowed, so the caller can feed the error back to the LLM for a fix.
"""
from __future__ import annotations

import ast
import sys

ALLOWED_TOP_LEVEL_MODULES = {"manim", "numpy"} | set(sys.stdlib_module_names)

DISALLOWED_CALL_NAMES = {"open"}  # file reads must not happen inside a scene


class ScopeViolation(RuntimeError):
    pass


def validate_scene_source(code: str) -> None:
    """Raise ScopeViolation with all problems found, or return None if clean."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        raise ScopeViolation(f"syntax error: {e}") from e

    problems: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top not in ALLOWED_TOP_LEVEL_MODULES:
                    problems.append(f"disallowed import: {alias.name!r} (only manim/numpy/stdlib allowed)")
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                problems.append("disallowed relative import (scenes must be self-contained)")
                continue
            top = (node.module or "").split(".")[0]
            if top not in ALLOWED_TOP_LEVEL_MODULES:
                problems.append(f"disallowed import: {node.module!r} (only manim/numpy/stdlib allowed)")
        elif isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else None
            if name in DISALLOWED_CALL_NAMES:
                problems.append(f"disallowed call: {name}(...) (scenes may not read files from disk)")

    if problems:
        raise ScopeViolation("; ".join(problems))

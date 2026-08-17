"""Tiny `.env` loader for the repo root — not python-dotenv, just enough for
a handful of KEY=VALUE lines so provider config (LLM_PROVIDER etc.) can live
in a file instead of a terminal env var that vanishes when the shell closes.

Real environment variables always win: this only fills in values that aren't
already set (os.environ.setdefault), so `$env:LLM_PROVIDER=...` set directly
in a terminal still overrides whatever `.env` says.
"""
from __future__ import annotations

import os
from pathlib import Path

_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def load(path: Path = _ENV_FILE) -> None:
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)

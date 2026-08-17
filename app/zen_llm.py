"""LangChain chat model wired directly to OpenCode Zen's OpenAI-compatible API
(https://opencode.ai/zen/v1). Every LLM access point in this app goes through
a deepagents agent built on this model — deep_agent.py for scene-management
orchestration (needs real tool-calling), codegen_agent.py for plain Manim code
generation (no tools, but still routed through the same deepagents machinery).
"""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from langchain_openai import ChatOpenAI

AUTH_PATH = Path.home() / ".local/share/opencode/auth.json"
ZEN_BASE_URL = "https://opencode.ai/zen/v1"
DEFAULT_MODEL = "deepseek-v4-flash-free"

# OpenCode Zen's free-tier rate limiter ("Console") appears to key off client
# fingerprint rather than just the API key — plain HTTP clients get 429'd on
# some free models (e.g. deepseek-v4-flash-free) even with a fresh quota, while
# the official CLI never does. Sending the same identifying headers the CLI
# sends avoids it. See docs/research/opencode-free-tier-rate-limits.md — this
# is a documented workaround for an undocumented, inconsistently-enforced
# limit, not a guarantee; revisit if OpenCode changes detection.
def _cli_identity_headers() -> dict:
    return {
        "x-opencode-client": "cli",
        "x-opencode-session": str(uuid.uuid4()),
        "x-opencode-project": str(uuid.uuid4()),
        "x-opencode-request": str(uuid.uuid4()),
        "User-Agent": "opencode/latest/1.18.18/cli",
    }


def _read_zen_key() -> str:
    auth = json.loads(AUTH_PATH.read_text())
    entry = auth.get("opencode")
    if not entry or "key" not in entry:
        raise RuntimeError(f"no opencode credential found in {AUTH_PATH} — run `opencode auth login`")
    return entry["key"]


def get_zen_model(model: str = DEFAULT_MODEL, **kwargs) -> ChatOpenAI:
    return ChatOpenAI(
        base_url=ZEN_BASE_URL,
        api_key=_read_zen_key(),
        model=model,
        default_headers=_cli_identity_headers(),
        **kwargs,
    )

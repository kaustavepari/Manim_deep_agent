"""One generic deepagents wrapper — every LLM access point in the app builds
its agent through here, passing a tool list only when it actually needs tool
use (deepagents itself already treats tools=[] as a plain-generation agent, so
there's no separate "no-tools" code path to maintain).

Provider selection lives here too: LLM_PROVIDER (env var, "zen" default /
"claude_cli") is resolved once per build_agent() call, the one seam every
agent in the app is built through. Leaving it unset is byte-for-byte the
prior behavior (always Zen). See .scratch/claude-cli-llm-provider/spec.md.

LLM_PROVIDER (and the claude_cli-specific CLAUDE_CLI_MODEL /
CLAUDE_CLI_TIMEOUT_SECONDS) can be set as real terminal env vars, or just
edited once in the repo-root `.env` file (see `.env.example`) — env_file.load()
below fills in anything not already set in the environment, so `.env` is a
persistent default and a terminal env var still overrides it per-session.
"""
from __future__ import annotations

import os

from deepagents import create_deep_agent

from . import env_file
from .claude_cli_llm import get_claude_cli_model
from .zen_llm import get_zen_model

env_file.load()

LLM_PROVIDER_ENV_VAR = "LLM_PROVIDER"


def _resolve_model(model: str | None):
    provider = os.environ.get(LLM_PROVIDER_ENV_VAR, "zen")
    if provider == "claude_cli":
        # Claude's own model choice comes from its own config (CLAUDE_CLI_MODEL),
        # not whatever Zen-specific model name a call site passed in — each
        # provider owns its own model/timeout settings independently.
        return get_claude_cli_model()
    if provider == "zen":
        model_kwargs = {"model": model} if model else {}
        return get_zen_model(**model_kwargs)
    raise ValueError(f"unknown {LLM_PROVIDER_ENV_VAR}: {provider!r} (expected 'zen' or 'claude_cli')")


def build_agent(system_prompt: str, tools: list | None = None, model: str | None = None, **kwargs):
    return create_deep_agent(
        model=_resolve_model(model), tools=tools or [], system_prompt=system_prompt, **kwargs
    )


def run_agent(agent, message: str) -> str:
    result = agent.invoke({"messages": [{"role": "user", "content": message}]})
    return result["messages"][-1].content

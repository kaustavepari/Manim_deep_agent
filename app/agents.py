"""One generic deepagents wrapper — every LLM access point in the app builds
its agent through here, passing a tool list only when it actually needs tool
use (deepagents itself already treats tools=[] as a plain-generation agent, so
there's no separate "no-tools" code path to maintain).
"""
from __future__ import annotations

from deepagents import create_deep_agent

from .zen_llm import get_zen_model


def build_agent(system_prompt: str, tools: list | None = None, model: str | None = None, **kwargs):
    model_kwargs = {"model": model} if model else {}
    return create_deep_agent(
        model=get_zen_model(**model_kwargs), tools=tools or [], system_prompt=system_prompt, **kwargs
    )


def run_agent(agent, message: str) -> str:
    result = agent.invoke({"messages": [{"role": "user", "content": message}]})
    return result["messages"][-1].content

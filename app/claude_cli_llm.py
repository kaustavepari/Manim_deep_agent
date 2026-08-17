"""LangChain chat model that shells out to the real, already-authenticated
`claude` CLI (`claude -p`, headless/non-interactive) instead of calling an
API directly. Selected via `LLM_PROVIDER=claude_cli` at the agents.py::
build_agent() provider boundary (app/agents.py) — see
.scratch/claude-cli-llm-provider/spec.md.

Issue 01 covered plain text/code generation. Issue 02 adds real tool-calling:
`claude -p`'s headless surface has no flag for arbitrary custom tool schemas
the way native function-calling APIs do, so `bind_tools()` instead injects
the bound tools' JSON schemas into the prompt and instructs Claude to answer
with a `###TOOL_CALLS###`-delimited JSON *array* when it wants to call one or
more tools (plain text otherwise) — parsed back into LangChain's standard
`AIMessage.tool_calls` shape. The array shape (not a single object) is what
preserves "declare_plan, then N parallel task() dispatches in one turn".

Every subprocess this module spawns is tracked in a small lock-guarded
registry from just before it blocks until it's confirmed dead, so a timeout
kills the process instead of leaving it to hang the way the
`pythagoras_geometric_proof` OpenCode incident did, and a server shutdown
hook (see kill_all_processes()) guarantees nothing outlives the app.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import uuid
from pathlib import Path
from typing import Any, Optional

from langchain_core.callbacks.manager import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from langchain_core.messages.tool import ToolCall
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Separate from Zen's own model/timeout config (zen_llm.py) by design — each
# provider owns its own tuning knobs so adjusting one never affects the other.
DEFAULT_TIMEOUT_SECONDS = 300.0
MODEL_ENV_VAR = "CLAUDE_CLI_MODEL"
TIMEOUT_ENV_VAR = "CLAUDE_CLI_TIMEOUT_SECONDS"

_ROLE_LABELS = {
    "system": "System",
    "human": "User",
    "ai": "Assistant",
    "tool": "Tool",
}

# Marker-delimited tool-calling protocol (issue 02). `claude -p` has no flag
# for arbitrary custom tool schemas, so this is the manual/templated
# substitute: tool schemas go in the prompt, and Claude is instructed to
# reply with exactly this block (a JSON array, even for one call) when it
# wants to call one or more tools.
TOOL_CALLS_START = "###TOOL_CALLS###"
TOOL_CALLS_END = "###END_TOOL_CALLS###"
_TOOL_CALLS_RE = re.compile(
    re.escape(TOOL_CALLS_START) + r"(.*?)" + re.escape(TOOL_CALLS_END), re.DOTALL
)

_TOOLS_PROMPT_TEMPLATE = """You are the Assistant in an ongoing tool-using conversation. Below is the \
full conversation so far, each message labeled by who sent it (System/User/Assistant/Tool). \
Continue it: produce ONLY your next message as the Assistant — no role label of your own, \
no repeating earlier messages, no commentary about the transcript itself.

--- Conversation so far ---
{transcript}
--- End of conversation ---

--- Tools available to you this turn (JSON schema) ---
{schema}

IMPORTANT: this session has no real function-calling API tools registered — the schema \
above is plain text, for your reference only, not a live API tool list. The ONLY way to \
invoke any of these tools is the plain-text marker block described below. Do NOT attempt \
a native/built-in tool call for any of them (including ones you've called successfully \
earlier in this same conversation) — there is nothing registered to receive it, and it \
will fail with an error instead of doing anything.

If (and only if) you want to call one or more of these tools this turn, respond with \
EXACTLY one block like this and nothing else — no text before or after it:
{start}
[{{"name": "<tool name>", "args": {{...}}}}]
{end}
The value must be a JSON array even for a single call — this is what lets you request \
several tool calls in the same turn (e.g. call declare_plan once, then dispatch several \
task() calls at once, all in the same array). If you don't want to call any tool this \
turn, just reply in plain text as normal, with no marker block at all.

Respond now with your next Assistant message.
"""


class ClaudeCliError(RuntimeError):
    """Raised when the `claude` CLI reports an error result, times out, or
    produces output that can't be parsed as its expected JSON shape."""


# --- subprocess registry ----------------------------------------------------
# A live claude subprocess is registered right before the call that blocks on
# it, and deregistered only once it's confirmed dead (exited on its own, or
# killed after a timeout). kill_all_processes() is wired into a server
# shutdown hook (see app/server.py) so nothing outlives the app.

_registry_lock = threading.Lock()
_live_processes: set[subprocess.Popen] = set()


def _register(proc: subprocess.Popen) -> None:
    with _registry_lock:
        _live_processes.add(proc)


def _deregister(proc: subprocess.Popen) -> None:
    with _registry_lock:
        _live_processes.discard(proc)


def kill_all_processes() -> int:
    """Kill every still-registered `claude` subprocess. Called from the
    server shutdown hook, mirroring the existing startup reconciliation hook
    (scene_manager.reconcile_interrupted / merge.reconcile_interrupted).
    Returns the number of processes actually killed."""
    with _registry_lock:
        procs = list(_live_processes)
    killed = 0
    for proc in procs:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
            killed += 1
        _deregister(proc)
    return killed


# --- CLI invocation ----------------------------------------------------------

def _build_command(model: str | None) -> list[str]:
    cmd = ["claude", "-p", "--output-format", "json", "--tools", "", "--no-session-persistence"]
    if model:
        cmd += ["--model", model]
    return cmd


def _invoke_claude_cli(prompt: str, *, model: str | None, timeout: float, cwd: Path) -> str:
    """Spawn `claude -p`, pipe `prompt` via stdin, and return its `result`
    text. Raises ClaudeCliError on a CLI-reported error, a timeout (the
    process is killed first), or unparseable output."""
    proc = subprocess.Popen(
        _build_command(model),
        cwd=cwd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    _register(proc)
    try:
        try:
            stdout, stderr = proc.communicate(input=prompt, timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
            raise ClaudeCliError(f"claude CLI timed out after {timeout}s and was killed") from None
    finally:
        # By this point the process has exited one way or another (normal
        # completion above, or kill()+wait() in the timeout branch) — safe
        # to deregister now that it's confirmed dead.
        _deregister(proc)

    if not stdout.strip():
        raise ClaudeCliError(f"claude CLI exited {proc.returncode} with no output: {stderr.strip()[:2000]}")

    try:
        # `raw_decode`, not `loads`: the CLI's stdout is occasionally not
        # *just* the JSON result object — e.g. an MCP client-capability log
        # line ("Client.listTools() called but server does not advertise
        # tools capability...") has been observed appended on its own line
        # after the JSON. `loads` demands the whole string be one JSON value
        # and rejects that trailing noise; `raw_decode` parses the first
        # complete JSON value and ignores whatever follows it.
        payload, _ = json.JSONDecoder().raw_decode(stdout.strip())
    except json.JSONDecodeError as e:
        raise ClaudeCliError(f"could not parse claude CLI output as JSON: {e}\noutput: {stdout[:2000]}") from e

    if payload.get("is_error"):
        raise ClaudeCliError(
            f"claude CLI reported an error (api_error_status={payload.get('api_error_status')}): "
            f"{payload.get('result') or 'unknown error'}"
        )

    return payload.get("result", "")


def _format_tool_calls_block(tool_calls: list[ToolCall]) -> str:
    calls = [{"name": tc["name"], "args": tc.get("args", {}), "id": tc.get("id")} for tc in tool_calls]
    return f"{TOOL_CALLS_START}\n{json.dumps(calls)}\n{TOOL_CALLS_END}"


def _transcript(messages: list[BaseMessage]) -> str:
    """Render the message history as a role-labeled transcript for the
    prompt. Every call is a fresh, stateless subprocess (no `--resume`), so
    the full history — including Claude's own prior tool picks, re-serialized
    in the same marker format — has to be re-sent every time, so it sees a
    consistent view of its own past turns."""
    parts = []
    for m in messages:
        role = _ROLE_LABELS.get(getattr(m, "type", None), m.__class__.__name__)
        content = m.content if isinstance(m.content, str) else json.dumps(m.content)
        if isinstance(m, AIMessage) and m.tool_calls:
            block = _format_tool_calls_block(m.tool_calls)
            content = f"{content}\n{block}" if content else block
        elif isinstance(m, ToolMessage):
            tool_name = m.name or "tool"
            content = f"[{tool_name} result, call_id={m.tool_call_id}] {content}"
        parts.append(f"{role}: {content}")
    return "\n\n".join(parts)


def _build_prompt(messages: list[BaseMessage], tools: list[dict] | None) -> str:
    transcript = _transcript(messages)
    if not tools:
        return transcript
    return _TOOLS_PROMPT_TEMPLATE.format(
        transcript=transcript, schema=json.dumps(tools, indent=2),
        start=TOOL_CALLS_START, end=TOOL_CALLS_END,
    )


def _parse_tool_calls(text: str) -> tuple[str, list[ToolCall] | None]:
    """Look for a `###TOOL_CALLS###`-delimited JSON array in `text`.
    Returns (content, tool_calls) — tool_calls is None (fail open to plain
    text, `content` unchanged) when there's no marker block, or the block
    exists but isn't parseable as the expected shape."""
    match = _TOOL_CALLS_RE.search(text)
    if not match:
        return text, None

    try:
        raw_calls = json.loads(match.group(1).strip())
        if not isinstance(raw_calls, list) or not raw_calls:
            raise ValueError("tool calls marker block must contain a non-empty JSON array")
        tool_calls: list[ToolCall] = [
            {
                "name": rc["name"],
                "args": rc.get("args") or {},
                "id": rc.get("id") or str(uuid.uuid4()),
                "type": "tool_call",
            }
            for rc in raw_calls
        ]
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return text, None

    remainder = (text[: match.start()] + text[match.end() :]).strip()
    return remainder, tool_calls


# --- chat model ---------------------------------------------------------------

class ClaudeCliChatModel(BaseChatModel):
    """A `BaseChatModel` backed by the `claude` CLI in headless mode, so
    deepagents (whose only model extension point is a BaseChatModel instance)
    can route generation through a user's Claude Code subscription login
    instead of a raw Anthropic API key. Supports both plain text/code
    generation and tool-calling via the marker-delimited prompt protocol
    (see claude_cli_llm.py's module docstring)."""

    model: Optional[str] = None
    timeout: float = DEFAULT_TIMEOUT_SECONDS
    cwd: Path = PROJECT_ROOT

    @property
    def _llm_type(self) -> str:
        return "claude-cli"

    def bind_tools(self, tools, *, tool_choice: str | None = None, **kwargs: Any):
        # deepagents unconditionally binds its own built-in tools (filesystem,
        # todo list, subagent dispatch) via this call on every agent it
        # builds, so this has to exist even for an agent with no custom tools
        # (issue 01). `convert_to_openai_tool` gives us JSON schema for the
        # prompt-injection protocol (module docstring) without hand-rolling
        # schema extraction. `self.bind(...)` returns a new bound Runnable
        # and does not mutate `self` — required for correctness, since
        # parallel task() dispatch (concurrent scene_builder sub-agents) can
        # call bind_tools concurrently against one shared model instance; a
        # mutable "currently bound tools" attribute here would race.
        formatted_tools = [convert_to_openai_tool(t) for t in tools]
        return self.bind(tools=formatted_tools, **kwargs)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        tools = kwargs.get("tools") or None
        prompt = _build_prompt(messages, tools)
        result_text = _invoke_claude_cli(prompt, model=self.model, timeout=self.timeout, cwd=self.cwd)
        content, tool_calls = _parse_tool_calls(result_text)
        if tool_calls:
            message = AIMessage(content=content, tool_calls=tool_calls)
        else:
            message = AIMessage(content=result_text)
        return ChatResult(generations=[ChatGeneration(message=message)])


def get_claude_cli_model(**kwargs) -> ClaudeCliChatModel:
    defaults: dict[str, Any] = {
        "model": os.environ.get(MODEL_ENV_VAR) or None,
        "timeout": _env_timeout(),
    }
    defaults.update(kwargs)
    return ClaudeCliChatModel(**defaults)


def _env_timeout() -> float:
    raw = os.environ.get(TIMEOUT_ENV_VAR)
    if not raw:
        return DEFAULT_TIMEOUT_SECONDS
    try:
        return float(raw)
    except ValueError:
        return DEFAULT_TIMEOUT_SECONDS

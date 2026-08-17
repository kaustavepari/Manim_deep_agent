"""Covers issues 01 and 02: ClaudeCliChatModel._generate()/bind_tools() and
the subprocess registry, at the subprocess-call seam (stubbed — no live
`claude` CLI needed; see .scratch/claude-cli-llm-provider/spec.md's Testing
Decisions).
"""
from __future__ import annotations

import json
import subprocess

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.tools import tool

from app import claude_cli_llm
from app.claude_cli_llm import ClaudeCliChatModel, ClaudeCliError


@tool
def get_weather(city: str) -> str:
    """Look up the weather for a city."""
    return f"sunny in {city}"


@tool
def set_alarm(hour: int, minute: int) -> str:
    """Set an alarm."""
    return f"alarm set for {hour}:{minute}"


class FakeProcess:
    """Stands in for subprocess.Popen: communicate() returns canned
    stdout/stderr, or raises subprocess.TimeoutExpired once (mirroring how a
    hung real process behaves) before succeeding on the follow-up kill+wait."""

    def __init__(self, stdout: str = "", stderr: str = "", returncode: int = 0, hang: bool = False):
        self._stdout = stdout
        self._stderr = stderr
        self.returncode = returncode
        self._hang = hang
        self.killed = False
        self.waited = False

    def communicate(self, input=None, timeout=None):
        if self._hang:
            raise subprocess.TimeoutExpired(cmd="claude", timeout=timeout)
        return self._stdout, self._stderr

    def kill(self):
        self.killed = True

    def wait(self):
        self.waited = True

    def poll(self):
        return 0 if self.killed else None


@pytest.fixture
def stub_popen(monkeypatch):
    """Patches subprocess.Popen (as claude_cli_llm imports it) to return a
    FakeProcess built from the given kwargs, and hands back the FakeProcess
    instance for assertions."""
    holder: dict = {}

    def _install(**fake_kwargs):
        proc = FakeProcess(**fake_kwargs)
        holder["proc"] = proc

        def _fake_popen(*args, **kwargs):
            return proc

        monkeypatch.setattr(claude_cli_llm.subprocess, "Popen", _fake_popen)
        return proc

    return _install


def _result_json(**fields) -> str:
    payload = {"is_error": False, "api_error_status": None, "result": "ok"}
    payload.update(fields)
    return json.dumps(payload)


def test_generate_returns_ai_message_on_success(stub_popen):
    stub_popen(stdout=_result_json(result="the generated code"))
    model = ClaudeCliChatModel()

    result = model._generate([SystemMessage(content="sys"), HumanMessage(content="write code")])

    message = result.generations[0].message
    assert isinstance(message, AIMessage)
    assert message.content == "the generated code"


def test_generate_raises_on_cli_error_result(stub_popen):
    stub_popen(stdout=_result_json(is_error=True, api_error_status=404, result="model not found"))
    model = ClaudeCliChatModel()

    with pytest.raises(ClaudeCliError, match="model not found"):
        model._generate([HumanMessage(content="hi")])


def test_generate_kills_process_and_deregisters_on_timeout(stub_popen):
    proc = stub_popen(hang=True)
    model = ClaudeCliChatModel(timeout=1.0)

    with pytest.raises(ClaudeCliError, match="timed out"):
        model._generate([HumanMessage(content="hi")])

    assert proc.killed
    assert proc.waited
    assert proc not in claude_cli_llm._live_processes


def test_registry_kill_all_kills_every_tracked_handle():
    a, b = FakeProcess(), FakeProcess()
    claude_cli_llm._register(a)
    claude_cli_llm._register(b)

    killed = claude_cli_llm.kill_all_processes()

    assert killed == 2
    assert a.killed and a.waited
    assert b.killed and b.waited
    assert a not in claude_cli_llm._live_processes
    assert b not in claude_cli_llm._live_processes


# --- issue 02: tool-calling via marker-parsed protocol -----------------------

def _tool_calls_response(calls: list[dict]) -> str:
    block = f"{claude_cli_llm.TOOL_CALLS_START}\n{json.dumps(calls)}\n{claude_cli_llm.TOOL_CALLS_END}"
    return _result_json(result=block)


def test_bind_tools_returns_new_bound_runnable_without_mutating_model():
    model = ClaudeCliChatModel()
    bound = model.bind_tools([get_weather, set_alarm])

    assert bound is not model
    assert bound.bound is model  # wraps the same instance, doesn't replace/mutate it
    assert model.timeout == ClaudeCliChatModel().timeout  # untouched by the bind call
    tool_names = {t["function"]["name"] for t in bound.kwargs["tools"]}
    assert tool_names == {"get_weather", "set_alarm"}


def test_single_well_formed_tool_call_parses_to_one_tool_call(stub_popen):
    stub_popen(stdout=_tool_calls_response([{"name": "get_weather", "args": {"city": "Paris"}}]))
    model = ClaudeCliChatModel().bind_tools([get_weather, set_alarm])

    result = model.invoke([HumanMessage(content="what's the weather in Paris?")])

    assert len(result.tool_calls) == 1
    assert result.tool_calls[0]["name"] == "get_weather"
    assert result.tool_calls[0]["args"] == {"city": "Paris"}


def test_multiple_tool_calls_in_one_array_parse_to_multiple_tool_calls(stub_popen):
    stub_popen(stdout=_tool_calls_response([
        {"name": "declare_plan", "args": {"scenes": []}},
        {"name": "get_weather", "args": {"city": "A"}},
        {"name": "get_weather", "args": {"city": "B"}},
    ]))
    model = ClaudeCliChatModel().bind_tools([get_weather, set_alarm])

    result = model.invoke([HumanMessage(content="plan then dispatch")])

    assert len(result.tool_calls) == 3
    assert [tc["name"] for tc in result.tool_calls] == ["declare_plan", "get_weather", "get_weather"]
    # Distinct ids so downstream ToolMessage results can be matched back correctly.
    assert len({tc["id"] for tc in result.tool_calls}) == 3


def test_response_with_no_marker_block_is_plain_text(stub_popen):
    stub_popen(stdout=_result_json(result="just a plain answer, no tools needed"))
    model = ClaudeCliChatModel().bind_tools([get_weather])

    result = model.invoke([HumanMessage(content="hi")])

    assert result.content == "just a plain answer, no tools needed"
    assert result.tool_calls == []


def test_malformed_marker_block_fails_open_to_plain_text(stub_popen):
    malformed = f"{claude_cli_llm.TOOL_CALLS_START}\nnot valid json{{{claude_cli_llm.TOOL_CALLS_END}"
    stub_popen(stdout=_result_json(result=malformed))
    model = ClaudeCliChatModel().bind_tools([get_weather])

    result = model.invoke([HumanMessage(content="hi")])

    assert result.tool_calls == []
    assert result.content == malformed

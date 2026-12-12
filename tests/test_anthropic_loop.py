import copy
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from ct_agent.anthropic_api import DEFAULT_MODEL, FALLBACK_BETA, messages_with_tools


def _text(t):
    return SimpleNamespace(type="text", text=t)


def _tool_use(id_, name, input_):
    return SimpleNamespace(type="tool_use", id=id_, name=name, input=input_)


def _response(content, stop_reason):
    return SimpleNamespace(content=content, stop_reason=stop_reason)


def _snapshotting_client(responses):
    """Mock whose .beta.messages.create snapshots kwargs per call (messages is mutated in place)."""
    client = MagicMock()
    snapshots = []
    it = iter(responses)

    def side_effect(**kwargs):
        snapshots.append(copy.copy(kwargs) | {"messages": list(kwargs["messages"])})
        return next(it)

    client.beta.messages.create.side_effect = side_effect
    client.snapshots = snapshots
    return client


ECHO_TOOL = [{"name": "echo", "description": "", "input_schema": {"type": "object"}}]


def test_single_tool_call_then_final():
    client = _snapshotting_client([
        _response([_text("calling"), _tool_use("tu_1", "echo", {"msg": "hi"})], "tool_use"),
        _response([_text("final answer")], "end_turn"),
    ])
    out = messages_with_tools(
        client=client, system_prompt="sys", user_message="q",
        tools=ECHO_TOOL, handlers={"echo": lambda a: {"echoed": a["msg"]}},
    )
    assert out == "final answer"
    assert client.beta.messages.create.call_count == 2
    last = client.snapshots[1]["messages"][-1]
    assert last["role"] == "user"
    assert last["content"] == [
        {"type": "tool_result", "tool_use_id": "tu_1", "content": json.dumps({"echoed": "hi"})}
    ]


def test_request_shape_defaults(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_MODEL", raising=False)
    client = _snapshotting_client([_response([_text("ok")], "end_turn")])
    messages_with_tools(client=client, system_prompt="sys", user_message="q",
                        tools=ECHO_TOOL, handlers={})
    req = client.snapshots[0]
    assert req["model"] == DEFAULT_MODEL
    assert req["system"] == "sys"
    assert req["tools"] == ECHO_TOOL
    assert req["betas"] == [FALLBACK_BETA]
    assert req["fallbacks"] == "default"
    assert "temperature" not in req


def test_no_tools_key_when_no_tools():
    client = _snapshotting_client([_response([_text("pong")], "end_turn")])
    messages_with_tools(client=client, system_prompt="", user_message="ping", tools=[], handlers={})
    assert "tools" not in client.snapshots[0]


def test_model_override_from_env(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_MODEL", "claude-opus-5-5")
    client = _snapshotting_client([_response([_text("ok")], "end_turn")])
    messages_with_tools(client=client, system_prompt="", user_message="q", tools=[], handlers={})
    assert client.snapshots[0]["model"] == "claude-opus-5-5"


def test_parallel_tool_uses_return_ordered_results_in_one_message():
    client = _snapshotting_client([
        _response([_tool_use("tu_a", "echo", {"msg": "a"}), _tool_use("tu_b", "echo", {"msg": "b"})], "tool_use"),
        _response([_text("done")], "end_turn"),
    ])
    messages_with_tools(client=client, system_prompt="", user_message="",
                        tools=ECHO_TOOL, handlers={"echo": lambda a: {"echoed": a["msg"]}})
    results = client.snapshots[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["tu_a", "tu_b"]
    assert json.loads(results[1]["content"]) == {"echoed": "b"}


def test_tool_error_and_unknown_tool_are_flagged():
    client = _snapshotting_client([
        _response([_tool_use("tu_x", "boom", {}), _tool_use("tu_y", "missing", {})], "tool_use"),
        _response([_text("ok")], "end_turn"),
    ])

    def bad(_args):
        raise ValueError("nope")

    messages_with_tools(client=client, system_prompt="", user_message="",
                        tools=ECHO_TOOL, handlers={"boom": bad})
    boom, missing = client.snapshots[1]["messages"][-1]["content"]
    assert boom["is_error"] is True and "ValueError" in boom["content"]
    assert missing["is_error"] is True and "no handler" in missing["content"]


def test_assistant_content_appended_verbatim():
    content = [_text("thinking aloud"), _tool_use("tu_1", "echo", {"msg": "x"})]
    client = _snapshotting_client([
        _response(content, "tool_use"),
        _response([_text("done")], "end_turn"),
    ])
    messages_with_tools(client=client, system_prompt="", user_message="q",
                        tools=ECHO_TOOL, handlers={"echo": lambda a: {"ok": True}})
    msgs = client.snapshots[1]["messages"]
    assert msgs[1] == {"role": "assistant", "content": content}


def test_refusal_returns_notice():
    client = _snapshotting_client([_response([], "refusal")])
    out = messages_with_tools(client=client, system_prompt="", user_message="q", tools=[], handlers={})
    assert "declined" in out


def test_max_iters_stops_loop():
    looping = [_response([_tool_use(f"tu_{i}", "echo", {"msg": "x"})], "tool_use") for i in range(3)]
    client = _snapshotting_client(looping)
    messages_with_tools(client=client, system_prompt="", user_message="q", tools=ECHO_TOOL,
                        handlers={"echo": lambda a: {}}, max_iters=3)
    assert client.beta.messages.create.call_count == 3

import copy
from unittest.mock import MagicMock

from ct_agent.bedrock import converse_with_tools


def _assistant_text(text: str) -> dict:
    return {
        "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
        "stopReason": "end_turn",
    }


def _assistant_tool_use(blocks: list[dict]) -> dict:
    return {
        "output": {"message": {"role": "assistant", "content": blocks}},
        "stopReason": "tool_use",
    }


def _snapshotting_client(responses: list[dict]):
    """A mock whose .converse captures a deep-copy of kwargs per call.

    converse_with_tools passes `messages` by reference, so MagicMock's native
    call_args_list would show the mutated list after each turn. We snapshot.
    """
    client = MagicMock()
    snapshots: list[dict] = []
    it = iter(responses)

    def side_effect(**kwargs):
        snapshots.append(copy.deepcopy(kwargs))
        return next(it)

    client.converse.side_effect = side_effect
    client.snapshots = snapshots  # attach for test inspection
    return client


def test_single_tool_call_then_final():
    client = _snapshotting_client([
        _assistant_tool_use([
            {"text": "I'll call the tool."},
            {"toolUse": {"toolUseId": "tu_1", "name": "echo", "input": {"msg": "hi"}}},
        ]),
        _assistant_text("final answer"),
    ])
    handlers = {"echo": lambda args: {"echoed": args["msg"]}}
    out = converse_with_tools(
        client=client,
        system_prompt="sys",
        user_message="q",
        tool_specs=[{"toolSpec": {"name": "echo", "description": "", "inputSchema": {"json": {"type": "object"}}}}],
        handlers=handlers,
    )
    assert out == "final answer"
    assert client.converse.call_count == 2

    # Second call must include a user message with a toolResult block for tu_1
    messages = client.snapshots[1]["messages"]
    assert messages[-1]["role"] == "user"
    tool_results = [b for b in messages[-1]["content"] if "toolResult" in b]
    assert len(tool_results) == 1
    assert tool_results[0]["toolResult"]["toolUseId"] == "tu_1"
    assert tool_results[0]["toolResult"]["status"] == "success"


def test_parallel_tool_uses_produce_ordered_results():
    client = _snapshotting_client([
        _assistant_tool_use([
            {"toolUse": {"toolUseId": "tu_a", "name": "echo", "input": {"msg": "a"}}},
            {"toolUse": {"toolUseId": "tu_b", "name": "echo", "input": {"msg": "b"}}},
        ]),
        _assistant_text("done"),
    ])
    out = converse_with_tools(
        client=client,
        system_prompt="",
        user_message="",
        tool_specs=[],
        handlers={"echo": lambda args: {"echoed": args["msg"]}},
    )
    assert out == "done"
    messages = client.snapshots[1]["messages"]
    results = [b["toolResult"] for b in messages[-1]["content"] if "toolResult" in b]
    assert [r["toolUseId"] for r in results] == ["tu_a", "tu_b"]
    assert results[0]["content"][0]["json"] == {"echoed": "a"}
    assert results[1]["content"][0]["json"] == {"echoed": "b"}


def test_tool_error_returns_error_status():
    client = _snapshotting_client([
        _assistant_tool_use([
            {"toolUse": {"toolUseId": "tu_x", "name": "boom", "input": {}}},
        ]),
        _assistant_text("ok"),
    ])

    def bad(_args):
        raise ValueError("nope")

    converse_with_tools(
        client=client,
        system_prompt="",
        user_message="",
        tool_specs=[],
        handlers={"boom": bad},
    )
    messages = client.snapshots[1]["messages"]
    tr = messages[-1]["content"][0]["toolResult"]
    assert tr["status"] == "error"
    assert "ValueError" in tr["content"][0]["text"]


def test_assistant_message_appended_verbatim():
    msg_content = [
        {"text": "thinking..."},
        {"toolUse": {"toolUseId": "tu_1", "name": "echo", "input": {"msg": "x"}}},
    ]
    client = _snapshotting_client([
        _assistant_tool_use(msg_content),
        _assistant_text("done"),
    ])
    converse_with_tools(
        client=client,
        system_prompt="",
        user_message="q",
        tool_specs=[],
        handlers={"echo": lambda a: {"ok": True}},
    )
    messages = client.snapshots[1]["messages"]
    assert messages[1]["role"] == "assistant"
    assert messages[1]["content"] == msg_content


def test_max_tokens_treated_as_terminal():
    client = MagicMock()
    client.converse.return_value = {
        "output": {"message": {"role": "assistant", "content": [{"text": "partial"}]}},
        "stopReason": "max_tokens",
    }
    out = converse_with_tools(
        client=client, system_prompt="", user_message="q",
        tool_specs=[], handlers={},
    )
    assert out == "partial"
    assert client.converse.call_count == 1

from unittest.mock import MagicMock

import pytest

from ct_agent import bedrock, llm

TOOLS = [{"name": "echo", "description": "d", "input_schema": {"type": "object"}}]


def test_default_provider_is_anthropic(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert llm.provider_name() == "anthropic"


def test_unknown_provider_rejected(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "other")
    with pytest.raises(ValueError):
        llm.provider_name()


def test_bedrock_dispatch_converts_tools(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "bedrock")
    client = MagicMock()
    client.converse.return_value = {
        "output": {"message": {"role": "assistant", "content": [{"text": "hi"}]}},
        "stopReason": "end_turn",
    }
    out = llm.run_tool_loop(system_prompt="s", user_message="q", tools=TOOLS, handlers={}, client=client)
    assert out == "hi"
    sent = client.converse.call_args.kwargs
    assert sent["toolConfig"]["tools"] == bedrock.to_tool_specs(TOOLS)
    assert sent["toolConfig"]["tools"][0]["toolSpec"]["inputSchema"] == {"json": {"type": "object"}}


def test_anthropic_dispatch(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    client = MagicMock()
    client.beta.messages.create.return_value = MagicMock(
        content=[MagicMock(type="text", text="hello")], stop_reason="end_turn"
    )
    out = llm.run_tool_loop(system_prompt="s", user_message="q", tools=TOOLS, handlers={}, client=client)
    assert out == "hello"
    assert client.converse.call_count == 0


def test_bedrock_client_uses_default_chain(monkeypatch):
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    session = MagicMock()
    monkeypatch.setattr(bedrock.boto3, "Session", MagicMock(return_value=session))
    bedrock.make_client()
    bedrock.boto3.Session.assert_called_once_with()
    session.client.assert_called_once_with("bedrock-runtime", region_name="eu-west-1")

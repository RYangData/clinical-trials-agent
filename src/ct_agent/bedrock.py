"""Amazon Bedrock backend: Converse API tool-use loop.

Credentials come from the standard AWS chain (environment variables, AWS_PROFILE,
SSO, instance role). Nothing account-specific is hard-coded.

Converse shape notes:
- tool spec:     {"toolSpec": {"name", "description", "inputSchema": {"json": <JSONSchema>}}}
- tool use:      {"toolUse": {"toolUseId", "name", "input": {...}}}
- tool result:   {"toolResult": {"toolUseId", "content": [{"json": {...}} | {"text": "..."}], "status": "success"|"error"}}

Loop invariants:
- Append response["output"]["message"] verbatim to history on every turn.
- When stopReason == "tool_use", execute every toolUse block and reply with a
  single user message holding the toolResult blocks in the same order.
- toolConfig is sent on every request.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Callable

import boto3

log = logging.getLogger(__name__)

DEFAULT_REGION = "us-east-1"
DEFAULT_MODEL = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"

ToolHandler = Callable[[dict[str, Any]], Any]


def make_client(region: str | None = None):
    """bedrock-runtime client from the default AWS credential chain."""
    region = region or os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or DEFAULT_REGION
    return boto3.Session().client("bedrock-runtime", region_name=region)


def default_model() -> str:
    return os.environ.get("BEDROCK_MODEL_ID", DEFAULT_MODEL)


def to_tool_specs(tools: list[dict]) -> list[dict]:
    """Neutral {name, description, input_schema} -> Converse toolSpec."""
    return [
        {"toolSpec": {"name": t["name"], "description": t["description"],
                      "inputSchema": {"json": t["input_schema"]}}}
        for t in tools
    ]


def converse_with_tools(
    *,
    client,
    system_prompt: str,
    user_message: str,
    tool_specs: list[dict],
    handlers: dict[str, ToolHandler],
    model_id: str | None = None,
    max_iters: int = 10,
    max_tokens: int = 4096,
    temperature: float = 0.0,
    trace_path: Path | None = None,
) -> str:
    """Run the Converse tool-use loop until end_turn. Returns final assistant text."""
    model_id = model_id or default_model()
    messages: list[dict] = [
        {"role": "user", "content": [{"text": user_message}]}
    ]
    tool_config = {"tools": tool_specs}

    for turn in range(max_iters):
        request = {
            "modelId": model_id,
            "system": [{"text": system_prompt}],
            "messages": messages,
            "inferenceConfig": {"maxTokens": max_tokens, "temperature": temperature},
        }
        if tool_specs:
            request["toolConfig"] = tool_config
        _trace(trace_path, {"turn": turn, "direction": "request", "body": request})
        response = client.converse(**request)
        _trace(trace_path, {"turn": turn, "direction": "response", "body": response})

        assistant_msg = response["output"]["message"]
        messages.append(assistant_msg)
        stop_reason = response.get("stopReason")

        if stop_reason == "tool_use":
            tool_uses = [
                block["toolUse"]
                for block in assistant_msg.get("content", [])
                if "toolUse" in block
            ]
            tool_results: list[dict] = []
            for use in tool_uses:
                name = use["name"]
                tool_use_id = use["toolUseId"]
                args = use.get("input") or {}
                handler = handlers.get(name)
                if handler is None:
                    tool_results.append(_error_result(tool_use_id, f"no handler for tool '{name}'"))
                    continue
                try:
                    result = handler(args)
                    tool_results.append({
                        "toolResult": {
                            "toolUseId": tool_use_id,
                            "content": [{"json": _ensure_jsonable(result)}],
                            "status": "success",
                        }
                    })
                except Exception as e:  # noqa: BLE001
                    log.exception("tool %s failed", name)
                    tool_results.append(_error_result(tool_use_id, f"{type(e).__name__}: {e}"))
            messages.append({"role": "user", "content": tool_results})
            continue

        if stop_reason in {"end_turn", "stop_sequence", "max_tokens"}:
            return _extract_text(assistant_msg)

        log.warning("unexpected stopReason=%s; treating as terminal", stop_reason)
        return _extract_text(assistant_msg)

    log.warning("hit max_iters=%d", max_iters)
    return _extract_text(messages[-1]) if messages else ""


def _error_result(tool_use_id: str, message: str) -> dict:
    return {
        "toolResult": {
            "toolUseId": tool_use_id,
            "content": [{"text": message}],
            "status": "error",
        }
    }


def _extract_text(message: dict) -> str:
    parts = [b.get("text", "") for b in message.get("content", []) if "text" in b]
    return "\n".join(p for p in parts if p).strip()


def _ensure_jsonable(value: Any) -> Any:
    """Bedrock requires JSON-serializable content for toolResult.json."""
    try:
        json.dumps(value)
        return value if isinstance(value, dict) else {"value": value}
    except (TypeError, ValueError):
        return {"value": str(value)}


def _trace(path: Path | None, payload: dict) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(payload, default=str) + "\n")

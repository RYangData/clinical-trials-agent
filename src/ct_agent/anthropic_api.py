"""Anthropic API backend: Messages API tool-use loop.

Reads ANTHROPIC_API_KEY (or any credential the Anthropic SDK resolves).
Model defaults to claude-sonnet-5-5; override with ANTHROPIC_MODEL.

Loop invariants:
- Append response.content verbatim as the assistant turn (this keeps any
  thinking blocks the model needs on the next request).
- On stop_reason == "tool_use", run every tool_use block and return all
  tool_result blocks in one user message.
- Requests opt into server-side refusal fallbacks, so a policy decline is
  retried on a fallback model inside the same call.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Callable

import anthropic

log = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-sonnet-5-5"
FALLBACK_BETA = "server-side-fallback-2026-07-01"

ToolHandler = Callable[[dict[str, Any]], Any]


def make_client() -> anthropic.Anthropic:
    return anthropic.Anthropic()


def default_model() -> str:
    return os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL)


def messages_with_tools(
    *,
    client,
    system_prompt: str,
    user_message: str,
    tools: list[dict],
    handlers: dict[str, ToolHandler],
    model: str | None = None,
    max_iters: int = 10,
    max_tokens: int = 16000,
    trace_path: Path | None = None,
) -> str:
    """Run the tool-use loop until the model stops calling tools. Returns final text."""
    model = model or default_model()
    messages: list[dict] = [{"role": "user", "content": user_message}]
    response = None

    for turn in range(max_iters):
        request: dict[str, Any] = {
            "model": model,
            "max_tokens": max_tokens,
            "system": system_prompt,
            "messages": messages,
            "betas": [FALLBACK_BETA],
            "fallbacks": "default",
        }
        if tools:
            request["tools"] = tools
        response = client.beta.messages.create(**request)
        _trace(trace_path, {"turn": turn, "direction": "response", "body": _dump(response)})
        messages.append({"role": "assistant", "content": response.content})

        if response.stop_reason == "tool_use":
            results = [
                _run_tool(block, handlers)
                for block in response.content
                if block.type == "tool_use"
            ]
            messages.append({"role": "user", "content": results})
            continue

        if response.stop_reason == "pause_turn":
            continue

        if response.stop_reason == "refusal":
            log.warning("model declined the request")
            return _extract_text(response) or "[the model declined to answer this request]"

        return _extract_text(response)

    log.warning("hit max_iters=%d", max_iters)
    return _extract_text(response) if response is not None else ""


def _run_tool(block, handlers: dict[str, ToolHandler]) -> dict:
    handler = handlers.get(block.name)
    if handler is None:
        return _tool_result(block.id, f"no handler for tool '{block.name}'", is_error=True)
    try:
        result = handler(dict(block.input or {}))
    except Exception as e:  # noqa: BLE001
        log.exception("tool %s failed", block.name)
        return _tool_result(block.id, f"{type(e).__name__}: {e}", is_error=True)
    return _tool_result(block.id, json.dumps(result, default=str))


def _tool_result(tool_use_id: str, content: str, is_error: bool = False) -> dict:
    out = {"type": "tool_result", "tool_use_id": tool_use_id, "content": content}
    if is_error:
        out["is_error"] = True
    return out


def _extract_text(response) -> str:
    parts = [b.text for b in response.content if getattr(b, "type", None) == "text"]
    return "\n".join(p for p in parts if p).strip()


def _dump(response) -> Any:
    return response.model_dump() if hasattr(response, "model_dump") else str(response)


def _trace(path: Path | None, payload: dict) -> None:
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(payload, default=str) + "\n")

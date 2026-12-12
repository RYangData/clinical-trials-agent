"""Model provider switch. Agents call `run_tool_loop` and never see the backend.

    LLM_PROVIDER=anthropic   (default) Anthropic API; needs ANTHROPIC_API_KEY.
    LLM_PROVIDER=bedrock     Amazon Bedrock Converse; standard AWS credential
                             chain (AWS_PROFILE / AWS_REGION / env keys / SSO).

Tools are passed in one neutral shape: {"name", "description", "input_schema"}.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any, Callable

PROVIDERS = ("anthropic", "bedrock")


def provider_name() -> str:
    name = os.environ.get("LLM_PROVIDER", "anthropic").strip().lower()
    if name not in PROVIDERS:
        raise ValueError(f"LLM_PROVIDER must be one of {PROVIDERS}, got {name!r}")
    return name


def run_tool_loop(
    *,
    system_prompt: str,
    user_message: str,
    tools: list[dict],
    handlers: dict[str, Callable[[dict[str, Any]], Any]],
    max_iters: int = 10,
    trace_path: Path | None = None,
    provider: str | None = None,
    client=None,
) -> str:
    provider = provider or provider_name()
    if provider == "bedrock":
        from ct_agent import bedrock

        return bedrock.converse_with_tools(
            client=client or bedrock.make_client(),
            system_prompt=system_prompt,
            user_message=user_message,
            tool_specs=bedrock.to_tool_specs(tools),
            handlers=handlers,
            max_iters=max_iters,
            trace_path=trace_path,
        )

    from ct_agent import anthropic_api

    return anthropic_api.messages_with_tools(
        client=client or anthropic_api.make_client(),
        system_prompt=system_prompt,
        user_message=user_message,
        tools=tools,
        handlers=handlers,
        max_iters=max_iters,
        trace_path=trace_path,
    )


def _ping() -> int:
    """Check credentials and model access: `python -m ct_agent.llm --ping`."""
    reply = run_tool_loop(
        system_prompt="Reply with exactly: pong",
        user_message="ping",
        tools=[],
        handlers={},
        max_iters=1,
    )
    print(f"provider={provider_name()} reply={reply!r}")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="ct_agent.llm")
    parser.add_argument("--ping", action="store_true", help="one tiny model call to check access")
    if parser.parse_args().ping:
        raise SystemExit(_ping())
    parser.print_help()

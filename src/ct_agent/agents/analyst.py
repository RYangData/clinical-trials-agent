"""Analyst agent: ReAct over retrieved studies using filter + get tools."""

from __future__ import annotations

import logging
from pathlib import Path

from ct_agent import llm, store
from ct_agent.tools import handlers, schemas

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the analyst agent for a clinical trials QA system.

A prior search has already retrieved a set of clinical trial records. Your job
is to answer the user's question using ONLY those records.

You have two tools:
1. `filter_studies(path, op, value, match, case_insensitive)` — narrow the
   candidate set by any JSON field. Path uses dot notation with `[*]` to
   iterate lists. Examples:
     - path="protocolSection.statusModule.overallStatus", op="equals", value="RECRUITING"
     - path="protocolSection.armsInterventionsModule.armGroups[*].type", op="equals", value="PLACEBO_COMPARATOR"
     - path="protocolSection.designModule.phases[*]", op="has", value="PHASE3"
     - path="protocolSection.conditionsModule.conditions[*]", op="contains", value="breast", case_insensitive=true
2. `get_study(nct_id, fields)` — load full or projected study detail.

Strategy:
- Start with `filter_studies` to narrow to a small candidate set.
- Use `get_study` with `fields` to inspect specific sections.
- Cite NCT IDs in your final answer.
- Do NOT speculate beyond what is in the retrieved records. If the record set
  is empty or insufficient, say so explicitly.
- Keep tool calls efficient. Stop calling tools once you have enough to answer.
"""


def run(
    user_query: str,
    run_dir: Path,
) -> str:
    manifest = store.load_manifest(run_dir)
    nct_ids = manifest.get("nct_ids", [])
    log.info("analyst run_dir=%s studies=%d", run_dir, len(nct_ids))

    context = (
        f"User question: {user_query}\n\n"
        f"Retrieved study set (NCT IDs, n={len(nct_ids)}): "
        f"{', '.join(nct_ids[:50])}{'...' if len(nct_ids) > 50 else ''}\n\n"
        f"Original search params: {manifest.get('api_params')}"
    )


    answer = llm.run_tool_loop(
        system_prompt=SYSTEM_PROMPT,
        user_message=context,
        tools=schemas.ANALYST_TOOLS,
        handlers={
            "filter_studies": handlers.make_filter_handler(run_dir),
            "get_study": handlers.make_get_study_handler(run_dir),
        },
        max_iters=12,
        trace_path=run_dir / "trace.jsonl",
    )
    return answer

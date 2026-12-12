"""Searcher agent: NL query -> CT.gov API params -> retrieved studies."""

from __future__ import annotations

import logging
from pathlib import Path

from ct_agent import llm, store
from ct_agent.clinicaltrials import CTGClient
from ct_agent.tools import handlers, schemas

log = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are the search agent for a clinical trials QA system.

Your job: translate the user's natural-language question into a SINGLE call to
the `search_clinical_trials` tool that will retrieve the relevant studies from
ClinicalTrials.gov.

Guidelines:
- Prefer STRUCTURED arguments (condition, intervention, sponsor, location,
  status, phase via `advanced`) over free-text `other_terms`.
- Use Essie syntax where helpful:
    - Phases via advanced: AREA[Phase]("PHASE2" OR "PHASE3")
    - Date ranges: AREA[StartDate]RANGE[2023-01-01,MAX]
- If the user asks about recruiting/active trials, set `status=["RECRUITING"]`
  (or include "NOT_YET_RECRUITING", "ACTIVE_NOT_RECRUITING" if implied).
- Call the tool ONCE. Only retry if the result is empty or clearly off-target.
  Maximum 3 calls.
- After the tool returns, write ONE short sentence summarizing what was retrieved
  (e.g. "Retrieved 42 studies on X."). Do NOT try to answer the user's actual
  question — that is handled by the downstream analyst agent.
"""


def run(user_query: str) -> Path:
    """Execute the searcher loop. Returns the path to the populated run dir."""
    run_dir = store.new_run(user_query, api_params={})
    log.info("searcher run_dir=%s", run_dir)


    with CTGClient() as ctg:
        search_handler = handlers.make_search_handler(run_dir, client=ctg)
        summary = llm.run_tool_loop(
            system_prompt=SYSTEM_PROMPT,
            user_message=user_query,
            tools=schemas.SEARCHER_TOOLS,
            handlers={"search_clinical_trials": search_handler},
            max_iters=6,
            trace_path=run_dir / "trace.jsonl",
        )
    log.info("searcher summary: %s", summary)
    return run_dir

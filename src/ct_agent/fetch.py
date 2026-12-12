"""Fetch studies from ClinicalTrials.gov into a run directory, without a model.

    ct-fetch --condition obesity --status RECRUITING --max-results 40
    ct-agent --run-dir data/retrieved/run_<ts> "which of these compare against placebo?"

Uses the same search tool the searcher agent calls, so the run directory has
the same layout (manifest.json plus one JSON file per study).
"""

from __future__ import annotations

import argparse
import sys

from ct_agent import store
from ct_agent.clinicaltrials import CTGClient
from ct_agent.tools.handlers import make_search_handler


def cli(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="ct-fetch")
    p.add_argument("--condition")
    p.add_argument("--intervention")
    p.add_argument("--sponsor")
    p.add_argument("--location")
    p.add_argument("--other-terms")
    p.add_argument("--advanced", help='Essie expression, e.g. AREA[Phase]"PHASE3"')
    p.add_argument("--status", action="append", help="repeatable, e.g. --status RECRUITING")
    p.add_argument("--max-results", type=int, default=50)
    args = p.parse_args(argv)

    tool_args = {
        "condition": args.condition,
        "intervention": args.intervention,
        "sponsor": args.sponsor,
        "location": args.location,
        "other_terms": args.other_terms,
        "advanced": args.advanced,
        "status": args.status,
        "max_results": args.max_results,
    }
    tool_args = {k: v for k, v in tool_args.items() if v}
    description = " ".join(f"{k}={v}" for k, v in tool_args.items())

    run_dir = store.new_run(f"fetch: {description}", api_params={})
    with CTGClient() as ctg:
        result = make_search_handler(run_dir, client=ctg)(tool_args)
    print(f"saved {result['count']} studies -> {run_dir}", file=sys.stderr)
    print(run_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())

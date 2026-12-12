"""CLI entry point.

    ct-agent "are there any phase 3 placebo-controlled lung cancer trials in California?"
    ct-agent --run-dir data/retrieved/run_... "which have overall survival as a primary outcome?"
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from ct_agent import store
from ct_agent.agents import analyst, searcher


def cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ct-agent")
    parser.add_argument("query", help="Natural-language question about clinical trials.")
    parser.add_argument(
        "--run-dir",
        type=Path,
        help="Reuse an existing retrieval directory (skips stage 1).",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    if args.run_dir:
        run_dir = args.run_dir.resolve()
        if not (run_dir / "manifest.json").exists():
            print(f"no manifest.json at {run_dir}", file=sys.stderr)
            return 2
        print(f"[reusing] {run_dir}", file=sys.stderr)
    else:
        print("[stage 1] searching ClinicalTrials.gov...", file=sys.stderr)
        run_dir = searcher.run(args.query)
        manifest = store.load_manifest(run_dir)
        print(f"[stage 1] retrieved {len(manifest.get('nct_ids', []))} studies -> {run_dir}",
              file=sys.stderr)

    print("[stage 2] analyzing...", file=sys.stderr)
    answer = analyst.run(args.query, run_dir)
    print()
    print(answer)
    print()
    print(f"(run dir: {run_dir})", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(cli())

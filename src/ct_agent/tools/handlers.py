"""Python implementations of the tools declared in tools/schemas.py.

Each factory returns a (name, handler) pair. Handlers take a single dict of
input args (the tool call arguments from the model) and return a JSON-serializable
dict that is sent back to the model as the tool result.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable

from ct_agent import filters, store
from ct_agent.clinicaltrials import CTGClient

log = logging.getLogger(__name__)

Handler = Callable[[dict[str, Any]], dict]


# ---------- searcher ----------

def make_search_handler(run_dir: Path, client: CTGClient | None = None) -> Handler:
    """Factory for `search_clinical_trials`. Writes studies into `run_dir`."""
    owned = client is None
    ctg = client or CTGClient()

    def handler(args: dict[str, Any]) -> dict:
        params = _args_to_ctg_params(args)
        max_results = int(args.get("max_results", 50))
        page_size = min(max_results, 50)
        max_pages = max(1, (max_results + page_size - 1) // page_size)

        log.info("search_clinical_trials params=%s max_results=%d", params, max_results)
        studies = ctg.search(params, page_size=page_size, max_pages=max_pages)
        studies = studies[:max_results]

        previews: list[dict] = []
        for s in studies:
            nct = store.save_study(run_dir, s)
            if not nct:
                continue
            previews.append(_preview(s))

        # persist merged params for reproducibility
        manifest = store.load_manifest(run_dir)
        merged = dict(manifest.get("api_params") or {})
        merged.update(params)
        manifest["api_params"] = merged
        (run_dir / "manifest.json").write_text(__import__("json").dumps(manifest, indent=2))

        return {
            "count": len(previews),
            "run_dir": str(run_dir),
            "api_params": params,
            "studies": previews,
        }

    handler.__close__ = (lambda: ctg.close()) if owned else (lambda: None)
    return handler


def _args_to_ctg_params(args: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if v := args.get("condition"):
        out["query.cond"] = v
    if v := args.get("intervention"):
        out["query.intr"] = v
    if v := args.get("sponsor"):
        out["query.spons"] = v
    if v := args.get("location"):
        out["query.locn"] = v
    if v := args.get("other_terms"):
        out["query.term"] = v
    if v := args.get("advanced"):
        out["filter.advanced"] = v
    if v := args.get("status"):
        out["filter.overallStatus"] = list(v) if isinstance(v, (list, tuple)) else [v]
    return out


def _preview(study: dict) -> dict:
    prot = study.get("protocolSection", {})
    ident = prot.get("identificationModule", {})
    status = prot.get("statusModule", {})
    design = prot.get("designModule", {})
    conds = prot.get("conditionsModule", {}).get("conditions", [])
    return {
        "nctId": ident.get("nctId"),
        "briefTitle": ident.get("briefTitle"),
        "overallStatus": status.get("overallStatus"),
        "phases": design.get("phases") or [],
        "conditions": conds[:5],
    }


# ---------- analyst ----------

def make_filter_handler(run_dir: Path) -> Handler:
    def handler(args: dict[str, Any]) -> dict:
        studies = store.load_all_studies(run_dir)
        matched = filters.filter_studies(
            studies,
            path=args["path"],
            op=args["op"],
            value=args.get("value"),
            match=args.get("match", "any"),
            case_insensitive=bool(args.get("case_insensitive", False)),
        )
        preview: list[dict] = []
        matched_set = set(matched)
        for s in studies:
            nct = s.get("protocolSection", {}).get("identificationModule", {}).get("nctId")
            if nct in matched_set:
                preview.append({
                    "nctId": nct,
                    "briefTitle": s["protocolSection"]["identificationModule"].get("briefTitle"),
                })
                if len(preview) >= 20:
                    break
        return {
            "matched_count": len(matched),
            "total_studies": len(studies),
            "matched_nct_ids": matched[:50],
            "preview": preview,
        }

    return handler


def make_get_study_handler(run_dir: Path) -> Handler:
    def handler(args: dict[str, Any]) -> dict:
        nct = args["nct_id"]
        try:
            study = store.load_study(run_dir, nct)
        except FileNotFoundError:
            return {"error": f"study {nct} not in run", "nct_id": nct}
        fields = args.get("fields") or []
        if not fields:
            return {"nct_id": nct, "study": study}
        projection: dict[str, Any] = {}
        for path in fields:
            vals = filters.resolve(study, path)
            projection[path] = vals if len(vals) != 1 else vals[0]
        return {"nct_id": nct, "projection": projection}

    return handler

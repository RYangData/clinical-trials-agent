"""On-disk document store for retrieved CT.gov studies.

Layout:
    data/retrieved/
        latest                       # text file holding the latest run dir name
        run_<ISO-ts>/
            manifest.json            # {query, api_params, created_at, nct_ids[]}
            NCT01234567.json         # raw study json
            ...
            trace.jsonl              # per-model-call trace (written by the provider backend)
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DATA_ROOT = Path(__file__).resolve().parents[2] / "data" / "retrieved"
LATEST_POINTER = DATA_ROOT / "latest"


def _now_ts() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H-%M-%S")


def new_run(user_query: str, api_params: dict[str, Any]) -> Path:
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    run_dir = DATA_ROOT / f"run_{_now_ts()}"
    run_dir.mkdir(parents=True, exist_ok=False)
    manifest = {
        "query": user_query,
        "api_params": api_params,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "nct_ids": [],
    }
    _write_json(run_dir / "manifest.json", manifest)
    LATEST_POINTER.write_text(run_dir.name)
    return run_dir


def save_study(run_dir: Path, study: dict) -> str | None:
    nct_id = _extract_nct_id(study)
    if not nct_id:
        return None
    _write_json(run_dir / f"{nct_id}.json", study)
    manifest_path = run_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    if nct_id not in manifest["nct_ids"]:
        manifest["nct_ids"].append(nct_id)
        _write_json(manifest_path, manifest)
    return nct_id


def load_study(run_dir: Path, nct_id: str) -> dict:
    return json.loads((run_dir / f"{nct_id}.json").read_text())


def load_all_studies(run_dir: Path) -> list[dict]:
    return [load_study(run_dir, nct) for nct in list_studies(run_dir)]


def list_studies(run_dir: Path) -> list[str]:
    manifest = json.loads((run_dir / "manifest.json").read_text())
    return list(manifest.get("nct_ids", []))


def load_manifest(run_dir: Path) -> dict:
    return json.loads((run_dir / "manifest.json").read_text())


def latest_run() -> Path | None:
    if not LATEST_POINTER.exists():
        return None
    name = LATEST_POINTER.read_text().strip()
    candidate = DATA_ROOT / name
    return candidate if candidate.exists() else None


def _extract_nct_id(study: dict) -> str | None:
    try:
        return study["protocolSection"]["identificationModule"]["nctId"]
    except (KeyError, TypeError):
        return None


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False))

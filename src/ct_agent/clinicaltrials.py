"""ClinicalTrials.gov v2 REST client.

Docs: https://clinicaltrials.gov/data-api/api

Notes:
- No auth. Base URL https://clinicaltrials.gov/api/v2.
- Pagination uses an opaque `nextPageToken`; subsequent requests must repeat
  ALL original params and pass the token in `pageToken`.
- `pageSize` max 1000 (silently coerced down).
- `/version.dataTimestamp` indicates last daily refresh.
- Uses `requests` (not httpx) because the CT.gov Envoy edge appears to reject
  httpx's TLS fingerprint with 403.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import requests

log = logging.getLogger(__name__)

BASE_URL = "https://clinicaltrials.gov/api/v2"
DEFAULT_TIMEOUT = 30.0
USER_AGENT = "clinical-trials-agent/0.1 (+https://clinicaltrials.gov/data-api)"

# CT.gov API query params we forward directly. Anything else is dropped.
_ALLOWED_PARAMS = {
    "query.cond",
    "query.term",
    "query.intr",
    "query.spons",
    "query.lead",
    "query.locn",
    "query.titles",
    "query.outc",
    "query.id",
    "query.patient",
    "filter.overallStatus",
    "filter.geo",
    "filter.ids",
    "filter.advanced",
    "filter.synonyms",
    "aggFilters",
    "geoDecay",
    "fields",
    "sort",
    "format",
    "markupFormat",
}


class CTGClient:
    def __init__(self, base_url: str = BASE_URL, timeout: float = DEFAULT_TIMEOUT):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._session = requests.Session()
        self._session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        })
        self._version_cache: dict | None = None

    def close(self) -> None:
        self._session.close()

    def __enter__(self) -> "CTGClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def get_version(self) -> dict:
        if self._version_cache is None:
            self._version_cache = self._get("/version", {})
        return self._version_cache

    def search(
        self,
        params: dict[str, Any],
        page_size: int = 50,
        max_pages: int = 3,
    ) -> list[dict]:
        """Paginate /studies. Returns a flat list of study dicts."""
        cleaned = _clean_params(params)
        cleaned["pageSize"] = min(max(int(page_size), 1), 1000)
        cleaned.setdefault("format", "json")

        studies: list[dict] = []
        page_token: str | None = None
        for page in range(max_pages):
            page_params = dict(cleaned)
            if page_token:
                page_params["pageToken"] = page_token
            body = self._get("/studies", page_params)
            batch = body.get("studies") or []
            studies.extend(batch)
            page_token = body.get("nextPageToken")
            log.info("ctg page=%d got=%d total_so_far=%d has_next=%s",
                     page, len(batch), len(studies), bool(page_token))
            if not page_token:
                break
        return studies

    def _get(self, path: str, params: dict[str, Any]) -> dict:
        url = f"{self.base_url}{path}"
        flat = _flatten(params)
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                r = self._session.get(url, params=flat, timeout=self.timeout)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise requests.HTTPError(f"retryable {r.status_code}", response=r)
                r.raise_for_status()
                return r.json()
            except (requests.HTTPError, requests.RequestException) as e:
                last_exc = e
                sleep = 0.5 * (2**attempt)
                log.warning("ctg %s attempt=%d err=%s sleep=%.1fs",
                            path, attempt, e, sleep)
                time.sleep(sleep)
        assert last_exc is not None
        raise last_exc


def _clean_params(params: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in params.items():
        if v is None or v == "":
            continue
        if k not in _ALLOWED_PARAMS:
            log.debug("ctg dropping unknown param %s", k)
            continue
        out[k] = v
    return out


def _flatten(params: dict[str, Any]) -> list[tuple[str, str]]:
    """CT.gov expects repeated keys for list params (e.g. filter.overallStatus)."""
    pairs: list[tuple[str, str]] = []
    for k, v in params.items():
        if isinstance(v, (list, tuple)):
            pairs.extend((k, str(item)) for item in v)
        else:
            pairs.append((k, str(v)))
    return pairs

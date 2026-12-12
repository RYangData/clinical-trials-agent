from unittest.mock import MagicMock, patch

import pytest
import requests

from ct_agent.clinicaltrials import CTGClient, _clean_params, _flatten


def test_clean_params_drops_unknown_and_empty():
    out = _clean_params({"query.cond": "cancer", "unknown": "x", "query.term": ""})
    assert out == {"query.cond": "cancer"}


def test_flatten_list_repeats_key():
    pairs = _flatten({"filter.overallStatus": ["RECRUITING", "COMPLETED"], "pageSize": 10})
    assert ("filter.overallStatus", "RECRUITING") in pairs
    assert ("filter.overallStatus", "COMPLETED") in pairs
    assert ("pageSize", "10") in pairs


def _fake_response(body: dict, status: int = 200):
    r = MagicMock(spec=requests.Response)
    r.status_code = status
    r.json.return_value = body
    if status >= 400:
        r.raise_for_status.side_effect = requests.HTTPError(f"{status}")
    else:
        r.raise_for_status.return_value = None
    return r


def test_search_paginates_and_repeats_params():
    page1 = {"studies": [{"protocolSection": {"identificationModule": {"nctId": "NCT1"}}}],
             "nextPageToken": "tok1"}
    page2 = {"studies": [{"protocolSection": {"identificationModule": {"nctId": "NCT2"}}}]}
    # no nextPageToken on page2 -> stop

    with CTGClient() as ctg:
        mock = MagicMock(side_effect=[_fake_response(page1), _fake_response(page2)])
        with patch.object(ctg._session, "get", mock):
            got = ctg.search({"query.cond": "cancer"}, page_size=1, max_pages=5)
    assert [s["protocolSection"]["identificationModule"]["nctId"] for s in got] == ["NCT1", "NCT2"]
    # Second call must repeat the same params plus pageToken
    second_call = mock.call_args_list[1]
    params = second_call.kwargs["params"]
    assert ("query.cond", "cancer") in params
    assert ("pageToken", "tok1") in params


def test_search_respects_max_pages():
    page = {"studies": [{"protocolSection": {"identificationModule": {"nctId": "NCTX"}}}],
            "nextPageToken": "keep-going"}
    with CTGClient() as ctg:
        mock = MagicMock(return_value=_fake_response(page))
        with patch.object(ctg._session, "get", mock):
            ctg.search({"query.cond": "x"}, page_size=1, max_pages=2)
    assert mock.call_count == 2


def test_search_retries_on_429(monkeypatch):
    page = {"studies": []}
    with CTGClient() as ctg:
        responses = [_fake_response({}, status=429), _fake_response(page)]
        mock = MagicMock(side_effect=responses)
        monkeypatch.setattr("ct_agent.clinicaltrials.time.sleep", lambda _: None)
        with patch.object(ctg._session, "get", mock):
            got = ctg.search({"query.cond": "x"}, page_size=1, max_pages=1)
    assert got == []
    assert mock.call_count == 2

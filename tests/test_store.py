import json

from ct_agent import store


def test_new_run_and_save_study(tmp_path, monkeypatch, sample_study):
    monkeypatch.setattr(store, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(store, "LATEST_POINTER", tmp_path / "latest")

    run_dir = store.new_run("q", {"query.cond": "x"})
    assert (run_dir / "manifest.json").exists()

    nct = store.save_study(run_dir, sample_study)
    assert nct == "NCT90000001"
    assert (run_dir / "NCT90000001.json").exists()

    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["nct_ids"] == ["NCT90000001"]

    loaded = store.load_study(run_dir, "NCT90000001")
    assert loaded["protocolSection"]["identificationModule"]["nctId"] == "NCT90000001"

    assert store.latest_run() == run_dir

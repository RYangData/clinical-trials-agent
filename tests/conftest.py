import json
from pathlib import Path

import pytest

SAMPLE_PATH = Path(__file__).resolve().parent / "fixtures" / "studies.json"


@pytest.fixture(scope="session")
def sample_response() -> dict:
    return json.loads(SAMPLE_PATH.read_text())


@pytest.fixture(scope="session")
def sample_study(sample_response) -> dict:
    return sample_response["studies"][0]


@pytest.fixture(autouse=True)
def _clean_provider_env(monkeypatch):
    """Keep tests hermetic: never pick up a real provider, model or AWS profile from the shell."""
    for var in ("LLM_PROVIDER", "ANTHROPIC_MODEL", "BEDROCK_MODEL_ID", "AWS_PROFILE", "AWS_REGION", "AWS_DEFAULT_REGION"):
        monkeypatch.delenv(var, raising=False)

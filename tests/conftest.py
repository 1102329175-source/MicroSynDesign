import pytest

from backend import config


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch):
    monkeypatch.setattr(config, "dotenv_values", lambda _path: {})
    for key in (
        "DEEPSEEK_API_KEY", "LLM_API_KEY", "LLM_PROVIDER", "LLM_BASE_URL", "LLM_MODEL",
        "LLM_TIMEOUT_SECONDS", "MICRO_LITERATURE_ONLINE", "OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL",
    ):
        monkeypatch.delenv(key, raising=False)

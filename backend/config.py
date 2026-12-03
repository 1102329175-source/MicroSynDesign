import os
from math import isfinite
from pathlib import Path

from dotenv import dotenv_values
from backend.llm.providers import PROVIDERS, validate_base_url

ROOT = Path(__file__).resolve().parents[1]


class Settings:
    def __init__(self, workspace: Path | None = None):
        env = {**dotenv_values(ROOT / ".env"), **os.environ}

        def value(key: str) -> str:
            return (env.get(key) or "").strip()

        self.workspace = ROOT / (workspace or Path(value("MICRO_WORKSPACE") or "workspace"))
        legacy = bool(value("OPENAI_API_KEY") or value("OPENAI_MODEL"))
        self.provider = value("LLM_PROVIDER").lower() or (
            "openai-compatible" if legacy and not value("DEEPSEEK_API_KEY") else "deepseek"
        )
        if self.provider not in PROVIDERS:
            raise ValueError(f"Unknown LLM_PROVIDER. Choose one of: {', '.join(PROVIDERS)}")
        self.provider_spec = PROVIDERS[self.provider]
        spec = self.provider_spec
        self.api_key = value(spec.key_env) if spec.key_env else ""
        self.model = (value(f"{spec.prefix}_MODEL") or spec.model) if spec.prefix else ""
        self.base_url = (value(f"{spec.prefix}_BASE_URL") or spec.base_url) if spec.prefix else ""
        if self.provider == "deepseek":
            self.api_key = self.api_key or value("LLM_API_KEY")
            self.model = value("DEEPSEEK_MODEL") or value("LLM_MODEL") or self.model
            self.base_url = value("DEEPSEEK_BASE_URL") or value("LLM_BASE_URL") or self.base_url
        elif self.provider == "openai-compatible" and legacy and not self.base_url:
            self.api_key = self.api_key or value("OPENAI_API_KEY")
            self.model = self.model or value("OPENAI_MODEL")
            self.base_url = self.base_url or value("OPENAI_BASE_URL") or PROVIDERS["openai"].base_url
        if self.base_url:
            self.base_url = validate_base_url(self.base_url)
        self.scoring_profile = value("MICRO_SCORING_PROFILE") or "simulation-v1"
        qwen_thinking = value("QWEN_ENABLE_THINKING").lower()
        if self.provider == "qwen" and qwen_thinking not in {"", "false"}:
            raise ValueError("QWEN_ENABLE_THINKING must be empty or false")
        self.model_options = spec.runtime_options(
            self.provider, False if qwen_thinking else None,
        )
        self.llm_timeout = float(value("LLM_TIMEOUT_SECONDS") or "45")
        if not isfinite(self.llm_timeout) or self.llm_timeout <= 0:
            raise ValueError("LLM_TIMEOUT_SECONDS must be a positive finite number")
        online = value("MICRO_LITERATURE_ONLINE").lower()
        self.literature_online = self.mode == "model" if not online else online == "true"
        self.science_online = value("MICRO_SCIENCE_ONLINE").lower() == "true"

    @property
    def mode(self):
        configured = self.model and self.base_url and (self.api_key or not self.provider_spec.requires_key)
        return "model" if configured else "demo"

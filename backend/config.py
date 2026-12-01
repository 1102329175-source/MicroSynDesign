import os
from math import isfinite
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]


class Settings:
    def __init__(self, workspace: Path | None = None):
        env = {**dotenv_values(ROOT / ".env"), **os.environ}

        def value(key: str) -> str:
            return (env.get(key) or "").strip()

        self.workspace = ROOT / (workspace or Path(value("MICRO_WORKSPACE") or "workspace"))
        legacy = bool(value("OPENAI_API_KEY") or value("OPENAI_MODEL"))
        self.provider = value("LLM_PROVIDER") or (
            "openai-compatible" if legacy and not value("DEEPSEEK_API_KEY") else "deepseek"
        )
        deepseek = self.provider == "deepseek"
        compatible = self.provider in {"openai", "openai-compatible"}
        self.api_key = value("LLM_API_KEY") or (
            value("DEEPSEEK_API_KEY") if deepseek else value("OPENAI_API_KEY") if compatible else ""
        )
        self.model = value("LLM_MODEL") or (
            "deepseek-flash" if deepseek else value("OPENAI_MODEL") if compatible else ""
        )
        self.base_url = value("LLM_BASE_URL") or (
            "https://api.deepseek.com" if deepseek else
            (value("OPENAI_BASE_URL") or "https://api.openai.com/v1") if compatible else ""
        )
        self.llm_timeout = float(value("LLM_TIMEOUT_SECONDS") or "45")
        if not isfinite(self.llm_timeout) or self.llm_timeout <= 0:
            raise ValueError("LLM_TIMEOUT_SECONDS must be a positive finite number")
        online = value("MICRO_LITERATURE_ONLINE").lower()
        self.literature_online = self.mode == "model" if not online else online == "true"

    @property
    def mode(self):
        return "model" if self.api_key and self.model and self.base_url and self.provider != "demo" else "demo"

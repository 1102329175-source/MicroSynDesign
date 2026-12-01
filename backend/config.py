import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


class Settings:
    def __init__(self, workspace: Path | None = None):
        load_dotenv(ROOT / ".env")
        self.workspace = ROOT / (workspace or Path(os.getenv("MICRO_WORKSPACE", "workspace")))
        self.literature_online = os.getenv("MICRO_LITERATURE_ONLINE", "false").lower() == "true"
        self.api_key = os.getenv("OPENAI_API_KEY", "").strip()
        self.model = os.getenv("OPENAI_MODEL", "").strip()
        self.base_url = os.getenv("OPENAI_BASE_URL", "").strip() or "https://api.openai.com/v1"

    @property
    def mode(self):
        return "model" if self.api_key and self.model else "demo"

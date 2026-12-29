"""Settings read from the environment and the .env file."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

# Never try to send traces without a key.
if not os.getenv("LANGSMITH_API_KEY"):
    os.environ["LANGSMITH_TRACING"] = "false"


def _env(name: str, default: str) -> str:
    return os.getenv(name) or default


SLOTS = {
    "09:00-11:00": "9 to 11 AM",
    "11:00-13:00": "11 AM to 1 PM",
    "13:00-15:00": "1 to 3 PM",
    "15:00-17:00": "3 to 5 PM",
}

MAX_WRONG_KEYS = 3
MAX_CALL_ATTEMPTS = 2
MAX_FOLLOW_UPS = 4  # stops a conversation from looping forever


@dataclass
class Settings:
    database_url: str = _env("DATABASE_URL", "postgresql://repair:repair@127.0.0.1:5433/repair")
    mongo_url: str = _env("MONGO_URL", "mongodb://127.0.0.1:27018")
    mongo_db: str = "repair"
    google_api_key: str = _env("GOOGLE_API_KEY", "")
    model: str = _env("GEMINI_MODEL", "gemini-3.5-flash-lite")
    embedding_model: str = _env("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001")
    offline: bool = False  # force the keyword-based fallback
    max_model_calls: int = int(_env("MAX_MODEL_CALLS", "0"))  # 0 = no cap; used on the public demo
    fail_fast: bool = False  # raise model errors instead of handing off to a human

    @property
    def use_gemini(self) -> bool:
        return bool(self.google_api_key) and not self.offline


def sandbox_settings(**overrides) -> Settings:
    """Separate databases for tests, so experiments never touch demo data."""
    url = _env("TEST_DATABASE_URL", "postgresql://repair:repair@127.0.0.1:5433/repair_test")
    return Settings(database_url=url, mongo_db="repair_test", **overrides)

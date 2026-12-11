import os
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = BASE_DIR / ".env"

# Load .env once at import time, and allow reload if needed
load_dotenv(dotenv_path=ENV_PATH)

DEFAULT_MODEL = "gemini-3.8-flash"
DEFAULT_DB_PATH = BASE_DIR / "tickets.db"


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    gemini_model: str
    database_path: Path


def get_settings() -> Settings:
    """Return current configuration loaded from .env and environment variables."""
    load_dotenv(dotenv_path=ENV_PATH, override=False)
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL
    db_path = Path(os.getenv("DATABASE_PATH", str(DEFAULT_DB_PATH)))
    return Settings(
        gemini_api_key=api_key,
        gemini_model=model,
        database_path=db_path,
    )

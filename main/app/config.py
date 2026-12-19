"""TruckMind v6 — Centralized configuration."""
import os
from pathlib import Path
from dotenv import load_dotenv

MAIN_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = MAIN_DIR.parent

load_dotenv(PROJECT_ROOT / ".env")


class Config:
    """Base configuration loaded from environment with safe defaults."""

    APP_NAME = "TruckMind v6"
    APP_VERSION = "6.0.0"

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-local-truckmind-v6-change-me")
    JSON_AS_ASCII = False

    MAIN_DIR = MAIN_DIR
    PROJECT_ROOT = PROJECT_ROOT
    KNOWLEDGE_DIR = MAIN_DIR / "knowledge"
    DATA_DIR = MAIN_DIR / "data"
    REF_DATA_DIR = DATA_DIR / "reference"
    REPORTS_DIR = REF_DATA_DIR / "rapports"
    GENERATED_REPORTS_DIR = DATA_DIR / "generated_reports"
    UPLOADS_DIR = PROJECT_ROOT / "uploads"

    DB_PATH = Path(
        os.environ.get("TRUCKMIND_DB_PATH", str(KNOWLEDGE_DIR / "truckmind_v6.db"))
    )
    LEGACY_DB_PATH = KNOWLEDGE_DIR / "truck_diagnostic.db"
    RESULTATS_JSON_PATH = REF_DATA_DIR / "resultats.json"
    LEGACY_HISTORY_JSON = MAIN_DIR / "conversations_history.json"
    CHROMA_DIR = Path(os.environ.get("CHROMA_DIR") or str(DATA_DIR))

    # LLM / RAG (lazy optional)
    GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "").strip()
    LLM_MODEL = os.environ.get("LLM_MODEL", "qwen/qwen3-32b").strip()
    EMBED_MODEL = os.environ.get("EMBED_MODEL", "intfloat/multilingual-e5-small").strip()
    TOP_K = 9

    # Security / CORS (default allows LAN access in local/university demo; restrict via .env CORS_ORIGINS)
    _cors_raw = os.environ.get("CORS_ORIGINS", "*")
    CORS_ORIGINS = [o.strip() for o in _cors_raw.split(",") if o.strip()]
    RATELIMIT_DEFAULT = os.environ.get("RATELIMIT_DEFAULT", "600 per hour")
    RATELIMIT_ENABLED = True

    # Multi-company defaults (demo segmentation)
    DEFAULT_COMPANY_ID = "atlas"
    COMPANIES = (
        {"id": "atlas", "name": "Transport Atlas", "code": "atlas"},
        {"id": "logimaroc", "name": "LogiMaroc", "code": "logimaroc"},
        {"id": "transnord", "name": "TransNord", "code": "transnord"},
    )
    VALID_COMPANY_IDS = frozenset(c["id"] for c in COMPANIES)


class TestConfig(Config):
    """Isolated test configuration."""

    TESTING = True
    RATELIMIT_ENABLED = False
    GROQ_API_KEY = ""

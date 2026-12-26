"""Konfiguration für ScrapeWacht (Umgebungsvariablen + Defaults)."""
from __future__ import annotations

import os
from pathlib import Path

APP_VERSION = "1.1.0"
APP_NAME = "ScrapeWacht"
APP_SLUG = "scrapewacht"

# app/backend/config.py -> parents[0]=backend, [1]=app, [2]=Repo-Root
BASE_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("SCRAPEWACHT_DATA", str(BASE_DIR / "data")))
DB_PATH = Path(os.environ.get("SCRAPEWACHT_DB", str(DATA_DIR / "scrapewacht.db")))
FRONTEND_DIST = Path(
    os.environ.get("SCRAPEWACHT_DIST", str(BASE_DIR / "app" / "frontend" / "dist"))
)

PORT = int(os.environ.get("SCRAPEWACHT_PORT", "8799"))
TIMEZONE = os.environ.get("SCRAPEWACHT_TZ", "Europe/Berlin")

OPENROUTER_BASE_URL = os.environ.get(
    "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
).rstrip("/")
DEFAULT_OPENROUTER_MODEL = os.environ.get("OPENROUTER_MODEL", "openai/gpt-4o-mini")

# Env-Fallbacks, falls nichts in der Datenbank gespeichert ist.
ENV_BROWSERLESS_URL = os.environ.get("BROWSERLESS_URL", "").strip()
ENV_BROWSERLESS_TOKEN = os.environ.get("BROWSERLESS_TOKEN", "").strip()
ENV_OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()

# Laufzeit-Limits
HTTP_TIMEOUT_SECONDS = float(os.environ.get("SCRAPEWACHT_HTTP_TIMEOUT", "60"))
MAX_ITEMS_HARD_LIMIT = 500
MAX_ITEMS_DEFAULT = 200
MAX_HTML_FOR_AI = 42000
MAX_RUN_HISTORY_PER_JOB = 200

# Benachrichtigungen (Telegram + ntfy) – Werte kommen aus DB (UI) oder Env als Fallback
TELEGRAM_BASE_URL = os.environ.get("TELEGRAM_BASE_URL", "https://api.telegram.org").rstrip("/")
ENV_TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
ENV_TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
ENV_NTFY_URL = os.environ.get("NTFY_URL", "").strip()
ENV_NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "").strip()

# Screenshots (Diagnose bei leeren Läufen)
SCREENSHOT_DIR = Path(os.environ.get("SCRAPEWACHT_SCREENSHOTS", str(DATA_DIR / "screenshots")))

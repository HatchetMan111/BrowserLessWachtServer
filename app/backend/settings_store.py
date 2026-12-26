"""Settings-Verwaltung: DB-Werte mit Env-Fallback, Maskierung für die UI."""
from __future__ import annotations

import config
import db

KEYS = (
    "browserless_url",
    "browserless_token",
    "openrouter_api_key",
    "openrouter_model",
    "telegram_bot_token",
    "telegram_chat_id",
    "ntfy_url",
    "ntfy_topic",
)

ENV_DEFAULTS = {
    "browserless_url": config.ENV_BROWSERLESS_URL,
    "browserless_token": config.ENV_BROWSERLESS_TOKEN,
    "openrouter_api_key": config.ENV_OPENROUTER_API_KEY,
    "openrouter_model": config.DEFAULT_OPENROUTER_MODEL,
    "telegram_bot_token": config.ENV_TELEGRAM_BOT_TOKEN,
    "telegram_chat_id": config.ENV_TELEGRAM_CHAT_ID,
    "ntfy_url": config.ENV_NTFY_URL,
    "ntfy_topic": config.ENV_NTFY_TOPIC,
}


def get(key: str) -> str:
    value = db.get_setting(key)
    if value is not None:
        return value
    return ENV_DEFAULTS.get(key, "")


def mask(secret: str) -> str:
    if not secret:
        return ""
    if len(secret) <= 4:
        return "••••"
    return "…" + secret[-4:]


def normalize_browserless_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if url.startswith("ws://"):
        url = "http://" + url[5:]
    elif url.startswith("wss://"):
        url = "https://" + url[6:]
    for suffix in ("/content", "/screenshot", "/pdf", "/scrape", "/function", "/debugger", "/docs"):
        if url.endswith(suffix):
            url = url[: -len(suffix)].rstrip("/")
    return url


def normalize_ntfy_url(url: str) -> str:
    url = (url or "").strip().rstrip("/")
    if url.startswith("ws://"):
        url = "http://" + url[5:]
    elif url.startswith("wss://"):
        url = "https://" + url[6:]
    return url


def status() -> dict:
    b_url = normalize_browserless_url(get("browserless_url"))
    b_token = get("browserless_token")
    o_key = get("openrouter_api_key")
    o_model = get("openrouter_model") or config.DEFAULT_OPENROUTER_MODEL
    tg_token = get("telegram_bot_token")
    tg_chat = get("telegram_chat_id")
    ntfy_url = normalize_ntfy_url(get("ntfy_url"))
    ntfy_topic = get("ntfy_topic")
    return {
        "browserless_url": b_url,
        "browserless_token_set": bool(b_token),
        "browserless_token_hint": mask(b_token),
        "browserless_configured": bool(b_url and b_token),
        "openrouter_api_key_set": bool(o_key),
        "openrouter_api_key_hint": mask(o_key),
        "openrouter_model": o_model,
        "openrouter_configured": bool(o_key and o_model),
        "openrouter_base_url": config.OPENROUTER_BASE_URL,
        "telegram_bot_token_set": bool(tg_token),
        "telegram_bot_token_hint": mask(tg_token),
        "telegram_chat_id": tg_chat,
        "telegram_configured": bool(tg_token and tg_chat),
        "ntfy_url": ntfy_url,
        "ntfy_topic": ntfy_topic,
        "ntfy_configured": bool(ntfy_url and ntfy_topic),
        "notifications_configured": bool((tg_token and tg_chat) or (ntfy_url and ntfy_topic)),
        "version": config.APP_VERSION,
    }


def runtime() -> dict:
    """Tatsächliche Werte (inkl. Secrets) für Server-seitige Aufrufe."""
    return {
        "browserless_url": normalize_browserless_url(get("browserless_url")),
        "browserless_token": get("browserless_token"),
        "openrouter_api_key": get("openrouter_api_key"),
        "openrouter_model": get("openrouter_model") or config.DEFAULT_OPENROUTER_MODEL,
        "telegram_bot_token": get("telegram_bot_token"),
        "telegram_chat_id": get("telegram_chat_id"),
        "ntfy_url": normalize_ntfy_url(get("ntfy_url")),
        "ntfy_topic": get("ntfy_topic"),
    }


def update(
    *,
    browserless_url: str | None = None,
    browserless_token: str | None = None,
    openrouter_api_key: str | None = None,
    openrouter_model: str | None = None,
    telegram_bot_token: str | None = None,
    telegram_chat_id: str | None = None,
    ntfy_url: str | None = None,
    ntfy_topic: str | None = None,
    clear_browserless_token: bool = False,
    clear_openrouter_api_key: bool = False,
    clear_telegram_bot_token: bool = False,
) -> dict:
    if browserless_url is not None:
        db.set_setting("browserless_url", normalize_browserless_url(browserless_url) or None)
    if clear_browserless_token:
        db.set_setting("browserless_token", None)
    elif browserless_token:
        db.set_setting("browserless_token", browserless_token.strip())
    if clear_openrouter_api_key:
        db.set_setting("openrouter_api_key", None)
    elif openrouter_api_key:
        db.set_setting("openrouter_api_key", openrouter_api_key.strip())
    if openrouter_model is not None:
        db.set_setting("openrouter_model", openrouter_model.strip() or None)
    if clear_telegram_bot_token:
        db.set_setting("telegram_bot_token", None)
    elif telegram_bot_token:
        db.set_setting("telegram_bot_token", telegram_bot_token.strip())
    if telegram_chat_id is not None:
        db.set_setting("telegram_chat_id", telegram_chat_id.strip() or None)
    if ntfy_url is not None:
        db.set_setting("ntfy_url", normalize_ntfy_url(ntfy_url) or None)
    if ntfy_topic is not None:
        db.set_setting("ntfy_topic", ntfy_topic.strip() or None)
    return status()

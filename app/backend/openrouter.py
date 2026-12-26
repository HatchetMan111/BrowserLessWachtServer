"""OpenRouter-Client: Chat-Completions (JSON), Key-Test und Modellliste."""
from __future__ import annotations

import time

import httpx

import config

_models_cache: dict = {"at": 0.0, "models": []}
_MODELS_TTL_SECONDS = 3600


class OpenRouterError(Exception):
    """Fehler mit einer Meldung, die direkt in der UI angezeigt werden kann."""


def _headers(api_key: str) -> dict:
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-Title": "ScrapeWacht",
    }


def _error_message(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict) and err.get("message"):
            return str(err["message"])[:300]
        if isinstance(err, str) and err.strip():
            return err.strip()[:300]
        if isinstance(data, dict) and data.get("message"):
            return str(data["message"])[:300]
    except ValueError:
        pass
    text = (resp.text or "").strip()
    return text[:300] if text else resp.reason_phrase or "unbekannter Fehler"


async def _request(method: str, url: str, *, api_key: str = "", json_body: dict | None = None,
                   timeout: float = 60) -> httpx.Response:
    headers = _headers(api_key) if api_key else {"X-Title": "ScrapeWacht"}
    try:
        async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
            resp = await client.request(method, url, headers=headers, json=json_body)
    except httpx.TimeoutException as exc:
        raise OpenRouterError(f"OpenRouter hat nicht rechtzeitig geantwortet (Timeout nach {int(timeout)} s).") from exc
    except httpx.HTTPError as exc:
        raise OpenRouterError(
            f"OpenRouter nicht erreichbar ({config.OPENROUTER_BASE_URL}): {type(exc).__name__}."
        ) from exc

    if resp.status_code in (401, 403):
        raise OpenRouterError(
            f"OpenRouter hat den API-Key abgelehnt (HTTP {resp.status_code}). Key prüfen bzw. neu erzeugen."
        )
    if resp.status_code == 402:
        raise OpenRouterError("OpenRouter: Guthaben aufgebraucht (HTTP 402). Credits aufladen oder anderes Modell wählen.")
    if resp.status_code == 429:
        raise OpenRouterError("OpenRouter: Rate-Limit erreicht (HTTP 429). Später erneut versuchen oder anderes Modell wählen.")
    if resp.status_code >= 400:
        raise OpenRouterError(f"OpenRouter-Fehler (HTTP {resp.status_code}): {_error_message(resp)}")
    return resp


async def chat(
    api_key: str,
    model: str,
    messages: list[dict],
    *,
    temperature: float = 0.1,
    max_tokens: int = 2200,
    timeout: float = 120,
) -> dict:
    if not api_key:
        raise OpenRouterError("OpenRouter-API-Key ist nicht konfiguriert – in den Einstellungen hinterlegen.")
    if not model:
        raise OpenRouterError("Kein OpenRouter-Modell ausgewählt – in den Einstellungen setzen.")
    url = f"{config.OPENROUTER_BASE_URL}/chat/completions"
    resp = await _request(
        "POST",
        url,
        api_key=api_key,
        json_body={
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        },
        timeout=timeout,
    )
    try:
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise OpenRouterError("OpenRouter lieferte eine unerwartete Antwort (kein choices/message-Inhalt).") from exc
    if isinstance(content, list):
        # Manche Provider liefern Content als Liste von Parts.
        content = "".join(
            part.get("text", "") if isinstance(part, dict) else str(part) for part in content
        )
    return {
        "content": content or "",
        "model": data.get("model") or model,
        "usage": data.get("usage") or {},
    }


async def test_key(api_key: str) -> dict:
    if not api_key:
        raise OpenRouterError("Kein OpenRouter-API-Key gespeichert.")
    resp = await _request("GET", f"{config.OPENROUTER_BASE_URL}/key", api_key=api_key, timeout=25)
    try:
        data = resp.json() if resp.content else {}
    except ValueError:
        data = {}
    info = data.get("data") if isinstance(data, dict) else {}
    if not isinstance(info, dict):
        info = {}
    return {
        "ok": True,
        "label": info.get("label") or "",
        "limit": info.get("limit"),
        "usage": info.get("usage"),
        "is_free_tier": info.get("is_free_tier"),
    }


async def list_models(refresh: bool = False) -> list[dict]:
    now = time.time()
    if not refresh and _models_cache["models"] and now - _models_cache["at"] < _MODELS_TTL_SECONDS:
        return _models_cache["models"]
    resp = await _request("GET", f"{config.OPENROUTER_BASE_URL}/models", timeout=30)
    try:
        data = resp.json()
        raw = data.get("data") if isinstance(data, dict) else []
    except ValueError as exc:
        raise OpenRouterError("OpenRouter-Modellliste konnte nicht gelesen werden.") from exc
    models = []
    for item in raw or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        pricing = item.get("pricing") or {}
        models.append(
            {
                "id": str(item["id"]),
                "name": str(item.get("name") or item["id"]),
                "context_length": item.get("context_length"),
                "prompt_price": pricing.get("prompt"),
                "completion_price": pricing.get("completion"),
            }
        )
    models.sort(key=lambda m: m["id"])
    _models_cache.update({"at": now, "models": models})
    return models

"""Browserless-Client: rendert Seiten über den selbstgehosteten Headless-Chromium."""
from __future__ import annotations

import time
from urllib.parse import quote

import httpx

import config


class BrowserlessError(Exception):
    """Fehler mit einer Meldung, die direkt in der UI angezeigt werden kann."""


def _endpoint(base_url: str, path: str, token: str) -> str:
    base = (base_url or "").strip().rstrip("/")
    return f"{base}{path}?token={quote(token, safe='')}"


def _extract_error_message(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        if isinstance(data, dict):
            for key in ("message", "error", "detail"):
                value = data.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()[:300]
                if isinstance(value, dict) and isinstance(value.get("message"), str):
                    return value["message"].strip()[:300]
    except ValueError:
        pass
    text = (resp.text or "").strip()
    return text[:300] if text else resp.reason_phrase or "unbekannter Fehler"


async def _post(
    base_url: str,
    token: str,
    path: str,
    payload: dict,
    *,
    timeout: float | None = None,
) -> httpx.Response:
    if not base_url or not token:
        raise BrowserlessError(
            "Browserless ist nicht konfiguriert – URL und Token in den Einstellungen hinterlegen."
        )
    url = _endpoint(base_url, path, token)
    try:
        async with httpx.AsyncClient(
            timeout=timeout or config.HTTP_TIMEOUT_SECONDS, follow_redirects=True
        ) as client:
            resp = await client.post(url, json=payload)
    except httpx.TimeoutException as exc:
        raise BrowserlessError(
            f"Browserless hat nicht rechtzeitig geantwortet (Timeout nach {int(timeout or config.HTTP_TIMEOUT_SECONDS)} s)."
        ) from exc
    except httpx.HTTPError as exc:
        raise BrowserlessError(
            f"Browserless nicht erreichbar ({base_url}): {type(exc).__name__}. URL und Netzwerk prüfen."
        ) from exc

    if resp.status_code in (401, 403):
        raise BrowserlessError(
            "Browserless hat den Token abgelehnt (HTTP %d). Token in den Einstellungen prüfen." % resp.status_code
        )
    if resp.status_code == 429:
        raise BrowserlessError(
            "Browserless ist ausgelastet (HTTP 429 – zu viele gleichzeitige Browser). Später erneut versuchen."
        )
    if resp.status_code >= 400:
        raise BrowserlessError(
            f"Browserless-Fehler (HTTP {resp.status_code}): {_extract_error_message(resp)}"
        )
    return resp


async def fetch_content(
    base_url: str,
    token: str,
    target_url: str,
    *,
    wait_ms: int = 0,
    wait_selector: str = "",
    timeout: float | None = None,
) -> dict:
    """Seite im Browserless-Chromium laden und gerendertes HTML zurückgeben."""
    payload: dict = {
        "url": target_url,
        "gotoOptions": {"waitUntil": "domcontentloaded", "timeout": 30000},
        "bestAttempt": True,
    }
    if wait_ms and int(wait_ms) > 0:
        payload["waitForTimeout"] = min(int(wait_ms), 15000)
    if wait_selector:
        payload["waitForSelector"] = {"selector": wait_selector, "timeout": 15000, "visible": False}

    resp = await _post(base_url, token, "/content", payload, timeout=timeout)
    html = resp.text or ""
    if not html.strip():
        raise BrowserlessError("Browserless hat leeres HTML zurückgegeben.")

    http_status = None
    raw_status = resp.headers.get("X-Response-Code")
    if raw_status and raw_status.strip().isdigit():
        http_status = int(raw_status.strip())
    final_url = (resp.headers.get("X-Response-URL") or "").strip() or target_url
    return {"html": html, "final_url": final_url, "http_status": http_status}


async def test_connection(base_url: str, token: str) -> dict:
    """Leichter Verbindungs-/Token-Test ohne externen Seitenaufruf (HTML-Modus)."""
    started = time.monotonic()
    resp = await _post(
        base_url,
        token,
        "/content",
        {"html": "<html><body><p>scrapewacht ok</p></body></html>"},
        timeout=20,
    )
    ok = "scrapewacht ok" in (resp.text or "")
    if not ok:
        raise BrowserlessError("Browserless antwortet, liefert aber nicht den erwarteten Testinhalt.")
    return {
        "ok": True,
        "latency_ms": int((time.monotonic() - started) * 1000),
        "url": base_url,
    }


async def screenshot(
    base_url: str,
    token: str,
    target_url: str,
    *,
    wait_ms: int = 0,
    wait_selector: str = "",
    full_page: bool = False,
    timeout: float | None = None,
) -> bytes:
    """Screenshot der Seite (PNG) als Diagnose, z.B. wenn ein Lauf 0 Einträge liefert."""
    payload: dict = {
        "url": target_url,
        "options": {"type": "png", "fullPage": bool(full_page)},
        "gotoOptions": {"waitUntil": "domcontentloaded", "timeout": 30000},
        "bestAttempt": True,
    }
    if wait_ms and int(wait_ms) > 0:
        payload["waitForTimeout"] = min(int(wait_ms), 15000)
    if wait_selector:
        payload["waitForSelector"] = {"selector": wait_selector, "timeout": 15000, "visible": False}
    resp = await _post(base_url, token, "/screenshot", payload, timeout=timeout or config.HTTP_TIMEOUT_SECONDS)
    if not resp.content:
        raise BrowserlessError("Browserless lieferte keinen Screenshot.")
    return resp.content

"""Benachrichtigungen bei Änderungen/Fehlern – Telegram und ntfy (optional)."""
from __future__ import annotations

from urllib.parse import quote

import httpx

import config
import settings_store


class NotifyError(Exception):
    """Fehler beim Senden – wird gesammelt und geloggt, nie an den Lauf weitergereicht."""


def _fmt(value: object) -> str:
    if value is None or value == "":
        return "–"
    if isinstance(value, float):
        if value == int(value):
            return f"{int(value):,}".replace(",", ".")
        return f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return str(value)


def build_change_text(job: dict, diff: dict) -> str:
    counts = []
    if diff.get("changed_count"):
        counts.append(f"{diff['changed_count']} geändert")
    if diff.get("added_count"):
        counts.append(f"{diff['added_count']} neu")
    if diff.get("removed_count"):
        counts.append(f"{diff['removed_count']} entfernt")
    lines = [f"🔔 ScrapeWacht: {job.get('name', 'Job')}", " · ".join(counts) if counts else "Änderungen erkannt"]
    changed = diff.get("changed") or []
    for item in changed[:5]:
        fields = list((item.get("fields") or {}).items())
        for field, change in fields[:2]:
            lines.append(
                f"• {item.get('key')}: {field} {_fmt(change.get('old'))} → {_fmt(change.get('new'))}"
            )
    if len(changed) > 5:
        lines.append(f"… und {len(changed) - 5} weitere geänderte Einträge")

    added = diff.get("added") or []
    if added:
        names = []
        for row in added[:3]:
            values = [v for v in (row.values() if isinstance(row, dict) else []) if v not in (None, "")]
            if values:
                names.append(str(values[0])[:60])
        if names:
            lines.append("Neu: " + ", ".join(names) + (f" (+{len(added) - len(names)})" if len(added) > len(names) else ""))
    removed = diff.get("removed") or []
    if removed:
        lines.append(f"Entfernt: {len(removed)} Eintr.")
    return "\n".join(lines)


def build_error_text(job: dict, run: dict) -> str:
    error = str(run.get("error") or "unbekannter Fehler").strip()[:300]
    return f"⚠️ ScrapeWacht: {job.get('name', 'Job')}\nLauf #{run.get('id')} fehlgeschlagen: {error}"


def text_for_run(job: dict, run: dict) -> str | None:
    """Nachrichtentext für einen Lauf – None, wenn nichts zu melden ist."""
    if not job.get("notify", True):
        return None
    status = run.get("status")
    if status == "error":
        return build_error_text(job, run)
    if status != "ok":
        return None
    diff = run.get("diff") or {}
    if diff.get("first_run"):
        return None
    if diff.get("added_count") or diff.get("removed_count") or diff.get("changed_count"):
        return build_change_text(job, diff)
    return None


async def send_telegram(base_url: str, token: str, chat_id: str, text: str) -> None:
    url = f"{base_url.rstrip('/')}/bot{token}/sendMessage"
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                url,
                json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
            )
    except httpx.HTTPError as exc:
        raise NotifyError(f"Telegram nicht erreichbar ({type(exc).__name__})") from exc
    if resp.status_code >= 400:
        raise NotifyError(f"Telegram-Fehler HTTP {resp.status_code}: {(resp.text or '')[:200]}")
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if isinstance(data, dict) and data.get("ok") is False:
        raise NotifyError(f"Telegram: {data.get('description') or 'ok=false'}")


async def send_ntfy(base_url: str, topic: str, text: str) -> None:
    url = f"{base_url.rstrip('/')}/{quote(topic.strip(), safe='')}"
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                url,
                content=text.encode("utf-8"),
                headers={"Title": "ScrapeWacht", "Tags": "bell"},
            )
    except httpx.HTTPError as exc:
        raise NotifyError(f"ntfy nicht erreichbar ({type(exc).__name__})") from exc
    if resp.status_code >= 400:
        raise NotifyError(f"ntfy-Fehler HTTP {resp.status_code}: {(resp.text or '')[:200]}")


async def dispatch(text: str) -> dict:
    """Nachricht an alle konfigurierten Kanäle schicken; Ergebnis pro Kanal."""
    cfg = settings_store.runtime()
    results: dict = {}
    if cfg.get("telegram_bot_token") and cfg.get("telegram_chat_id"):
        try:
            await send_telegram(
                config.TELEGRAM_BASE_URL,
                cfg["telegram_bot_token"],
                cfg["telegram_chat_id"],
                text,
            )
            results["telegram"] = {"ok": True}
        except NotifyError as exc:
            results["telegram"] = {"ok": False, "error": str(exc)}
    if cfg.get("ntfy_url") and cfg.get("ntfy_topic"):
        try:
            await send_ntfy(cfg["ntfy_url"], cfg["ntfy_topic"], text)
            results["ntfy"] = {"ok": True}
        except NotifyError as exc:
            results["ntfy"] = {"ok": False, "error": str(exc)}
    return results


async def notify_run(job: dict, run: dict) -> dict:
    """Benachrichtigung für einen abgeschlossenen Lauf – fehlertolerant, nie blockierend."""
    try:
        text = text_for_run(job, run)
        if not text:
            return {}
        results = await dispatch(text)
        if results:
            print(
                f"[notify] Job {job.get('id')} ({job.get('name')}): {results}",
                flush=True,
            )
        return results
    except Exception as exc:  # noqa: BLE001 – Benachrichtigung darf Läufe nie stören
        print(
            f"[notify] Benachrichtigung für Job {job.get('id')} fehlgeschlagen: "
            f"{type(exc).__name__}: {exc}",
            flush=True,
        )
        return {}

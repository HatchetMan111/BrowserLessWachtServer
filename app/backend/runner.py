"""Orchestrierung: Job-Läufe, KI-Vorschau, Einzel-Extraktion."""
from __future__ import annotations

import asyncio
import time

import ai_plan
import browserless
import config
import db
import extract
import notify
import settings_store


class ConfigError(Exception):
    """Fehlende Konfiguration (Browserless/OpenRouter) – UI-freundliche Meldung."""


class JobBusyError(Exception):
    """Für diesen Job läuft bereits ein Abruf."""


class JobNotFoundError(Exception):
    """Job existiert nicht."""


_locks: dict[int, asyncio.Lock] = {}


def _lock_for(job_id: int) -> asyncio.Lock:
    lock = _locks.get(job_id)
    if lock is None:
        lock = asyncio.Lock()
        _locks[job_id] = lock
    return lock


def _require_browserless(cfg: dict) -> tuple[str, str]:
    if not cfg.get("browserless_url") or not cfg.get("browserless_token"):
        raise ConfigError(
            "Browserless ist nicht konfiguriert – bitte in den Einstellungen URL und Token hinterlegen."
        )
    return cfg["browserless_url"], cfg["browserless_token"]


def _require_all(cfg: dict) -> tuple[str, str, str, str]:
    url, token = _require_browserless(cfg)
    if not cfg.get("openrouter_api_key"):
        raise ConfigError(
            "OpenRouter-API-Key ist nicht konfiguriert – bitte in den Einstellungen hinterlegen."
        )
    return url, token, cfg["openrouter_api_key"], cfg["openrouter_model"]


def _wait_params(plan: dict | None) -> tuple[int, str]:
    if not isinstance(plan, dict):
        return 1200, ""
    try:
        wait_ms = max(0, min(int(plan.get("wait_ms") or 0), 15000))
    except (TypeError, ValueError):
        wait_ms = 0
    wait_selector = str(plan.get("wait_selector") or "").strip()
    return wait_ms, wait_selector


async def execute_job(job_id: int, trigger: str = "manual") -> dict:
    """Job synchron ausführen und den Lauf-Datensatz zurückgeben (auch bei Fehler)."""
    lock = _lock_for(job_id)
    if lock.locked():
        raise JobBusyError("Für diesen Job läuft bereits ein Abruf.")
    async with lock:
        job = db.get_job(job_id)
        if not job:
            raise JobNotFoundError("Job nicht gefunden.")
        return await _execute_locked(job, trigger)


async def _capture_diagnostic_screenshot(
    b_url: str, b_token: str, job: dict, run_id: int, wait_ms: int, wait_selector: str
) -> tuple[str | None, str | None]:
    """Screenshot speichern, wenn ein Lauf 0 Einträge geliefert hat (Fehlersuche)."""
    try:
        png = await browserless.screenshot(
            b_url, b_token, job["url"], wait_ms=wait_ms, wait_selector=wait_selector
        )
        name = f"run-{run_id}.png"
        config.SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        (config.SCREENSHOT_DIR / name).write_bytes(png)
        return name, None
    except Exception as exc:  # noqa: BLE001 – Diagnose darf den Lauf nicht kippen
        return None, f"Diagnose-Screenshot fehlgeschlagen: {exc}"


async def _execute_locked(job: dict, trigger: str) -> dict:
    cfg = settings_store.runtime()
    run_id = db.create_run(job["id"], trigger)
    db.set_job_last_run(job["id"], run_id)
    started = time.monotonic()
    try:
        b_url, b_token = _require_browserless(cfg)
        plan = extract.validate_plan(job.get("plan") or {})
        wait_ms, wait_selector = _wait_params(plan)
        page = await browserless.fetch_content(
            b_url, b_token, job["url"], wait_ms=wait_ms, wait_selector=wait_selector
        )
        result = extract.extract_items(page["html"], plan, base_url=page.get("final_url") or job["url"])
        warnings = list(result.get("warnings") or [])
        http_status = page.get("http_status")
        if isinstance(http_status, int) and http_status >= 400:
            warnings.append(f"Seite antwortete mit HTTP {http_status}.")

        screenshot_name = None
        if not result["items"]:
            screenshot_name, shot_warning = await _capture_diagnostic_screenshot(
                b_url, b_token, job, run_id, wait_ms, wait_selector
            )
            if shot_warning:
                warnings.append(shot_warning)

        previous = db.latest_ok_run(job["id"], before_run_id=run_id)
        previous_items = previous["data"] if previous else None
        key_field = plan.get("key_field") or plan["fields"][0]["name"]
        diff = extract.diff_items(previous_items, result["items"], key_field)
        db.finish_run(
            run_id,
            "ok",
            data=result["items"],
            diff=diff,
            duration_ms=int((time.monotonic() - started) * 1000),
            http_status=http_status,
            final_url=page.get("final_url"),
            item_count=len(result["items"]),
            warnings=warnings,
            screenshot=screenshot_name,
        )
    except Exception as exc:  # Lauf wird als Fehler gespeichert, nicht geworfen
        message = str(exc).strip() or type(exc).__name__
        db.finish_run(
            run_id,
            "error",
            error=message[:2000],
            duration_ms=int((time.monotonic() - started) * 1000),
        )
    run = db.get_run(run_id)
    if run:
        await notify.notify_run(db.get_job(job["id"]) or job, run)
    return run


async def analyze(
    url: str,
    goal: str,
    *,
    feedback: str = "",
    previous_plan: dict | None = None,
    limit: int | None = 60,
) -> dict:
    """Seite laden, KI-Plan erzeugen, Vorschau-Extraktion (max. 2 KI-Versuche)."""
    cfg = settings_store.runtime()
    b_url, b_token, o_key, o_model = _require_all(cfg)

    plan_hint = previous_plan if isinstance(previous_plan, dict) and previous_plan else None
    wait_ms, wait_selector = _wait_params(plan_hint) if plan_hint else (1500, "")
    page = await browserless.fetch_content(
        b_url, b_token, url, wait_ms=wait_ms, wait_selector=wait_selector
    )

    attempts = 0
    current_feedback = feedback
    current_previous = plan_hint
    last_plan: dict = {}
    last_meta: dict = {}
    last_result: dict = {"items": [], "warnings": [], "total_found": 0}

    for attempt in range(2):
        attempts += 1
        try:
            ai = await ai_plan.generate_plan(
                page["html"],
                url,
                goal,
                api_key=o_key,
                model=o_model,
                feedback=current_feedback,
                previous_plan=current_previous,
            )
        except ai_plan.PlanProblem:
            raise
        except extract.PlanError as exc:
            if attempt == 0:
                prefix = f"{feedback.strip()}\n\n" if feedback.strip() else ""
                current_feedback = (
                    prefix
                    + f"Dein vorheriger Plan war ungültig ({exc}). "
                    "Bitte korrigiere den Plan und verwende ausschließlich gültige CSS-Selektoren."
                )
                continue
            raise

        plan = ai["plan"]
        last_plan = plan
        last_meta = ai["meta"]

        # Beim zweiten Versuch: Seite mit den vom Plan gewünschten Wartezeiten neu laden.
        if attempt == 1:
            new_wait_ms, new_wait_sel = _wait_params(plan)
            if (new_wait_ms, new_wait_sel) != (wait_ms, wait_selector):
                try:
                    page = await browserless.fetch_content(
                        b_url, b_token, url, wait_ms=new_wait_ms, wait_selector=new_wait_sel
                    )
                    wait_ms, wait_selector = new_wait_ms, new_wait_sel
                except browserless.BrowserlessError:
                    pass

        last_result = extract.extract_items(page["html"], plan, base_url=page.get("final_url") or url)
        if last_result["items"]:
            break
        current_previous = plan
        extra = " ".join(last_result["warnings"])
        current_feedback = (
            "Der vorherige Plan lieferte 0 Einträge. "
            + (extra + " " if extra else "")
            + "Bitte die Selektoren anhand des HTML genau prüfen und korrigieren (item_selector und fields)."
        )

    items = last_result["items"]
    shown = items if limit is None else items[:limit]
    return {
        "plan": last_plan,
        "summary": last_meta.get("ai_summary") or last_plan.get("summary", ""),
        "items": shown,
        "item_count": len(items),
        "total_found": last_result.get("total_found", len(items)),
        "warnings": last_result.get("warnings", []),
        "attempts": attempts,
        "model": last_meta.get("model", ""),
        "usage": last_meta.get("usage", {}),
        "html_chars": last_meta.get("html_chars", 0),
    }


async def extract_only(url: str, plan: dict) -> dict:
    """Gespeicherten/entworfenen Plan auf eine Seite anwenden (ohne KI)."""
    cfg = settings_store.runtime()
    b_url, b_token = _require_browserless(cfg)
    normal_plan = extract.validate_plan(plan)
    wait_ms, wait_selector = _wait_params(normal_plan)
    page = await browserless.fetch_content(
        b_url, b_token, url, wait_ms=wait_ms, wait_selector=wait_selector
    )
    result = extract.extract_items(page["html"], normal_plan, base_url=page.get("final_url") or url)
    return {
        "plan": normal_plan,
        "items": result["items"],
        "item_count": len(result["items"]),
        "total_found": result.get("total_found", len(result["items"])),
        "warnings": result.get("warnings", []),
    }

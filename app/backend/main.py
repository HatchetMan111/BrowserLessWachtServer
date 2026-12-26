"""ScrapeWacht – FastAPI-Backend: REST-API, Scheduler, gebautes React-Frontend."""
from __future__ import annotations

import csv
import io
import json
import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

import browserless
import config
import db
import extract
import notify
import openrouter
import runner
import scheduler
import settings_store

logging.basicConfig(level=logging.INFO, format="[scrapewacht] %(levelname)s %(message)s")
log = logging.getLogger("scrapewacht")


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    db.mark_stale_runs()
    scheduler.start()
    log.info("ScrapeWacht %s gestartet (Port %s, DB %s)", config.APP_VERSION, config.PORT, config.DB_PATH)
    yield
    scheduler.stop()


app = FastAPI(
    title="ScrapeWacht",
    version=config.APP_VERSION,
    description="KI-gestütztes Scraping mit Browserless und OpenRouter – Jobs, Cron, Historie und Diff.",
    lifespan=lifespan,
)
app.add_middleware(GZipMiddleware, minimum_size=1024)


# ── Hilfsfunktionen ──────────────────────────────────────────────────────────

def clean_url(value: str) -> str:
    url = (value or "").strip()
    if len(url) > 2000:
        raise HTTPException(status_code=400, detail="URL ist zu lang (max. 2000 Zeichen).")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(
            status_code=400,
            detail="Ungültige URL – bitte vollständig mit http:// oder https:// angeben.",
        )
    return url


def clean_name(value: str, url: str) -> str:
    name = (value or "").strip()[:120]
    if name:
        return name
    parsed = urlparse(url)
    host = parsed.netloc or "Scraper"
    path = parsed.path.strip("/")
    if path:
        return f"{host}/{path[:40]}"[:120]
    return host[:120]


def clean_cron(value: str) -> str:
    try:
        return scheduler.validate_cron(value or "")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def clean_plan(value: dict) -> dict:
    try:
        return extract.validate_plan(value or {})
    except extract.PlanError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


def clean_browserless_url(value: str) -> str:
    url = settings_store.normalize_browserless_url(value)
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(
            status_code=400,
            detail="Browserless-URL ungültig – z.B. http://10.120.1.50:3000 angeben.",
        )
    return url


def clean_ntfy_url(value: str) -> str:
    url = settings_store.normalize_ntfy_url(value)
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise HTTPException(
            status_code=400,
            detail="ntfy-URL ungültig – z.B. https://ntfy.sh oder die URL deines ntfy-Servers angeben.",
        )
    return url


def job_public(job: dict) -> dict:
    out = dict(job)
    out["next_run"] = scheduler.next_run_for(job["id"])
    out["fields"] = [
        {"name": f["name"], "type": f.get("type", "text")} for f in (out.get("plan") or {}).get("fields", [])
    ]
    return out


def run_runner_error(exc: Exception) -> HTTPException:
    if isinstance(exc, runner.ConfigError):
        return HTTPException(status_code=412, detail=str(exc))
    if isinstance(exc, extract.PlanError):
        return HTTPException(status_code=422, detail=str(exc))
    if isinstance(exc, (browserless.BrowserlessError, openrouter.OpenRouterError)):
        return HTTPException(status_code=502, detail=str(exc))
    return HTTPException(status_code=500, detail=f"Interner Fehler: {type(exc).__name__}: {exc}")


# ── Modelle ──────────────────────────────────────────────────────────────────

class SettingsUpdate(BaseModel):
    browserless_url: str | None = None
    browserless_token: str | None = None
    openrouter_api_key: str | None = None
    openrouter_model: str | None = None
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None
    ntfy_url: str | None = None
    ntfy_topic: str | None = None
    clear_browserless_token: bool = False
    clear_openrouter_api_key: bool = False
    clear_telegram_bot_token: bool = False


class JobCreate(BaseModel):
    name: str = ""
    url: str
    goal: str = Field(default="", max_length=2000)
    plan: dict
    cron: str = ""
    enabled: bool = True
    notify: bool = True


class JobUpdate(BaseModel):
    name: str | None = None
    url: str | None = None
    goal: str | None = None
    plan: dict | None = None
    cron: str | None = None
    enabled: bool | None = None
    notify: bool | None = None


class PreviewRequest(BaseModel):
    url: str
    goal: str
    feedback: str = Field(default="", max_length=2000)
    previous_plan: dict | None = None


class ExtractRequest(BaseModel):
    url: str
    plan: dict


class QuickRequest(BaseModel):
    url: str
    goal: str
    name: str = ""
    cron: str = ""
    save: bool = False


# ── Basis ────────────────────────────────────────────────────────────────────

@app.get("/health")
def health() -> dict:
    return {"status": "ok", "app": config.APP_SLUG, "version": config.APP_VERSION}


@app.get("/api/meta")
def meta() -> dict:
    return {
        "app": config.APP_NAME,
        "version": config.APP_VERSION,
        "settings": settings_store.status(),
        "stats": db.stats(),
        "timezone": config.TIMEZONE,
        "examples": [
            "Alle Produktnamen und Preise auf dieser Seite",
            "Alle Artikelüberschriften, Links und Datumsangaben",
            "Alle Zeilen der Tabelle mit Name, Wert und Datum",
        ],
    }


@app.get("/api/settings")
def get_settings() -> dict:
    return settings_store.status()


@app.put("/api/settings")
def update_settings(body: SettingsUpdate) -> dict:
    b_url = None
    if body.browserless_url is not None:
        b_url = clean_browserless_url(body.browserless_url)
    if body.openrouter_model is not None and len(body.openrouter_model) > 200:
        raise HTTPException(status_code=400, detail="Modellname ist zu lang.")
    if body.telegram_bot_token is not None and len(body.telegram_bot_token) > 300:
        raise HTTPException(status_code=400, detail="Telegram-Bot-Token ist zu lang.")
    if body.telegram_chat_id is not None and len(body.telegram_chat_id) > 100:
        raise HTTPException(status_code=400, detail="Telegram-Chat-ID ist zu lang.")
    if body.ntfy_topic is not None and len(body.ntfy_topic) > 200:
        raise HTTPException(status_code=400, detail="ntfy-Topic ist zu lang.")
    ntfy_url = None
    if body.ntfy_url is not None:
        ntfy_url = clean_ntfy_url(body.ntfy_url)
    return settings_store.update(
        browserless_url=b_url,
        browserless_token=(body.browserless_token or "").strip() or None,
        openrouter_api_key=(body.openrouter_api_key or "").strip() or None,
        openrouter_model=body.openrouter_model,
        telegram_bot_token=(body.telegram_bot_token or "").strip() or None,
        telegram_chat_id=body.telegram_chat_id,
        ntfy_url=ntfy_url,
        ntfy_topic=body.ntfy_topic,
        clear_browserless_token=body.clear_browserless_token,
        clear_openrouter_api_key=body.clear_openrouter_api_key,
        clear_telegram_bot_token=body.clear_telegram_bot_token,
    )


@app.post("/api/settings/test/browserless")
async def test_browserless() -> dict:
    cfg = settings_store.runtime()
    b_url, b_token = cfg["browserless_url"], cfg["browserless_token"]
    if not b_url or not b_token:
        raise HTTPException(
            status_code=412,
            detail="Browserless ist nicht konfiguriert – erst URL und Token speichern.",
        )
    try:
        result = await browserless.test_connection(b_url, b_token)
        return {"ok": True, **result}
    except browserless.BrowserlessError as exc:
        return {"ok": False, "error": str(exc)}


@app.post("/api/settings/test/openrouter")
async def test_openrouter() -> dict:
    cfg = settings_store.runtime()
    if not cfg["openrouter_api_key"]:
        raise HTTPException(
            status_code=412,
            detail="OpenRouter-API-Key ist nicht konfiguriert – erst Key speichern.",
        )
    try:
        result = await openrouter.test_key(cfg["openrouter_api_key"])
        return {"ok": True, **result}
    except openrouter.OpenRouterError as exc:
        return {"ok": False, "error": str(exc)}


@app.post("/api/settings/test/notify")
async def test_notify() -> dict:
    cfg = settings_store.runtime()
    telegram_ready = bool(cfg.get("telegram_bot_token") and cfg.get("telegram_chat_id"))
    ntfy_ready = bool(cfg.get("ntfy_url") and cfg.get("ntfy_topic"))
    if not (telegram_ready or ntfy_ready):
        raise HTTPException(
            status_code=412,
            detail="Keine Benachrichtigung konfiguriert – erst Telegram oder ntfy speichern.",
        )
    results = await notify.dispatch("🔔 ScrapeWacht Testnachricht – Benachrichtigungen funktionieren.")
    return {"ok": any(item.get("ok") for item in results.values()), "results": results}


@app.get("/api/models")
async def models(refresh: bool = Query(default=False)) -> dict:
    try:
        items = await openrouter.list_models(refresh=refresh)
    except openrouter.OpenRouterError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"models": items, "count": len(items)}


# ── Vorschau / Einzel-Extraktion ─────────────────────────────────────────────

@app.post("/api/preview")
async def preview(body: PreviewRequest) -> dict:
    url = clean_url(body.url)
    goal = (body.goal or "").strip()
    if len(goal) < 3:
        raise HTTPException(status_code=400, detail="Bitte beschreiben, welche Daten extrahiert werden sollen.")
    try:
        return await runner.analyze(
            url, goal, feedback=body.feedback or "", previous_plan=body.previous_plan
        )
    except Exception as exc:  # noqa: BLE001 – in HTTP-Fehler mit klarer Meldung übersetzen
        raise run_runner_error(exc) from exc


@app.post("/api/extract")
async def extract_endpoint(body: ExtractRequest) -> dict:
    url = clean_url(body.url)
    plan = clean_plan(body.plan)
    try:
        return await runner.extract_only(url, plan)
    except Exception as exc:  # noqa: BLE001
        raise run_runner_error(exc) from exc


@app.post("/api/quick")
async def quick(body: QuickRequest) -> dict:
    """Ein-Aufruf-API für Agenten: URL + Ziel → Plan + Daten (optional als Job speichern)."""
    url = clean_url(body.url)
    goal = (body.goal or "").strip()
    if len(goal) < 3:
        raise HTTPException(status_code=400, detail="Bitte ein Ziel angeben (z.B. 'Alle Produkte und Preise').")
    try:
        result = await runner.analyze(url, goal, limit=None)
    except Exception as exc:  # noqa: BLE001
        raise run_runner_error(exc) from exc
    if body.save:
        cron = clean_cron(body.cron)
        plan = clean_plan(result["plan"])
        job = db.create_job(clean_name(body.name, url), url, goal, plan, cron, True)
        scheduler.sync_job(job)
        result["job_id"] = job["id"]
    return result


# ── Jobs ─────────────────────────────────────────────────────────────────────

@app.get("/api/jobs")
def list_jobs() -> list[dict]:
    return [job_public(job) for job in db.list_jobs()]


@app.post("/api/jobs", status_code=201)
def create_job(body: JobCreate) -> dict:
    url = clean_url(body.url)
    cron = clean_cron(body.cron)
    plan = clean_plan(body.plan)
    job = db.create_job(
        clean_name(body.name, url),
        url,
        (body.goal or "").strip(),
        plan,
        cron,
        body.enabled,
        body.notify,
    )
    scheduler.sync_job(job)
    return job_public(job)


def _get_job_or_404(job_id: int) -> dict:
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job nicht gefunden.")
    return job


@app.get("/api/jobs/{job_id}")
def get_job(job_id: int) -> dict:
    job = _get_job_or_404(job_id)
    out = job_public(job)
    last = db.latest_run(job_id)
    out["last_run"] = None
    if last:
        out["last_run"] = {
            "id": last["id"],
            "status": last["status"],
            "started_at": last["started_at"],
            "finished_at": last.get("finished_at"),
            "duration_ms": last.get("duration_ms"),
            "item_count": last.get("item_count"),
            "error": last.get("error"),
            "trigger": last.get("trigger"),
            "diff": db._compact_diff(last.get("diff")),
            "warnings": last.get("warnings", []),
            "has_screenshot": last.get("has_screenshot", False),
        }
    return out


@app.patch("/api/jobs/{job_id}")
def update_job(job_id: int, body: JobUpdate) -> dict:
    _get_job_or_404(job_id)
    updates: dict[str, Any] = {}
    if body.name is not None:
        updates["name"] = (body.name or "").strip()[:120] or _get_job_or_404(job_id)["name"]
    if body.url is not None:
        updates["url"] = clean_url(body.url)
    if body.goal is not None:
        updates["goal"] = body.goal.strip()[:2000]
    if body.plan is not None:
        updates["plan"] = clean_plan(body.plan)
    if body.cron is not None:
        updates["cron"] = clean_cron(body.cron)
    if body.enabled is not None:
        updates["enabled"] = bool(body.enabled)
    if body.notify is not None:
        updates["notify"] = bool(body.notify)
    job = db.update_job(job_id, **updates)
    scheduler.sync_job(job)
    return job_public(job)


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: int) -> dict:
    _get_job_or_404(job_id)
    scheduler.sync_job({"id": job_id, "cron": "", "enabled": False})
    db.delete_job(job_id)
    return {"ok": True}


@app.post("/api/jobs/{job_id}/run")
async def run_job_now(job_id: int) -> dict:
    _get_job_or_404(job_id)
    try:
        return await runner.execute_job(job_id, trigger="manual")
    except runner.JobBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except runner.JobNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/jobs/{job_id}/runs")
def job_runs(job_id: int, limit: int = Query(default=30, ge=1, le=200)) -> list[dict]:
    _get_job_or_404(job_id)
    return db.list_runs(job_id, limit=limit)


@app.get("/api/jobs/{job_id}/latest")
def job_latest(job_id: int) -> dict:
    _get_job_or_404(job_id)
    run = db.latest_run(job_id)
    if not run:
        raise HTTPException(status_code=404, detail="Noch keine Läufe vorhanden.")
    return run


# ── Läufe ────────────────────────────────────────────────────────────────────

@app.get("/api/runs/{run_id}")
def get_run(run_id: int) -> dict:
    run = db.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Lauf nicht gefunden.")
    return run


def _safe_filename(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", (value or "job")).strip("-").lower()
    return slug[:50] or "job"


@app.get("/api/runs/{run_id}/screenshot")
def run_screenshot(run_id: int) -> Response:
    run = db.get_run(run_id)
    if not run or not run.get("screenshot"):
        raise HTTPException(status_code=404, detail="Kein Screenshot für diesen Lauf.")
    name = Path(str(run["screenshot"])).name
    base = config.SCREENSHOT_DIR.resolve()
    path = (base / name).resolve()
    try:
        path.relative_to(base)
    except ValueError:
        raise HTTPException(status_code=404, detail="Kein Screenshot für diesen Lauf.") from None
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Screenshot-Datei nicht gefunden.")
    return FileResponse(path, media_type="image/png", headers={"Cache-Control": "no-cache"})


@app.get("/api/runs/{run_id}/export")
def export_run(run_id: int, format: str = Query(default="csv")) -> Response:
    run = db.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Lauf nicht gefunden.")
    rows = run.get("data") or []
    if run.get("status") != "ok" or not rows:
        raise HTTPException(status_code=422, detail="Dieser Lauf enthält keine exportierbaren Daten.")
    base = f"scrapewacht-{_safe_filename(run.get('job_name') or '')}-lauf-{run_id}"

    if format == "json":
        payload = {
            "run_id": run_id,
            "job": run.get("job_name"),
            "url": run.get("job_url"),
            "started_at": run.get("started_at"),
            "finished_at": run.get("finished_at"),
            "items": rows,
        }
        return Response(
            content=json.dumps(payload, ensure_ascii=False, indent=2),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{base}.json"'},
        )
    if format != "csv":
        raise HTTPException(status_code=400, detail="Format muss csv oder json sein.")

    field_names = [f["name"] for f in (run.get("plan") or {}).get("fields", [])]
    for row in rows:
        for key in row:
            if key not in field_names:
                field_names.append(key)
    buffer = io.StringIO()
    buffer.write("\ufeff")  # BOM für Excel
    writer = csv.DictWriter(buffer, fieldnames=field_names, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow({key: ("" if row.get(key) is None else row.get(key)) for key in field_names})
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{base}.csv"'},
    )


# ── Frontend (gebautes React/Vite-dist + PWA) ────────────────────────────────

@app.get("/{path:path}", include_in_schema=False)
def serve_frontend(path: str) -> Response:
    dist = config.FRONTEND_DIST.resolve()
    if path.startswith("api/") or path == "api":
        raise HTTPException(status_code=404, detail="Not Found")
    if path:
        candidate = (dist / path).resolve()
        try:
            candidate.relative_to(dist)
        except ValueError:
            raise HTTPException(status_code=404, detail="Not Found") from None
        if candidate.is_file():
            headers = {}
            media_type = None
            if path in ("sw.js", "manifest.webmanifest", "index.html"):
                headers["Cache-Control"] = "no-cache"
            if path.endswith(".webmanifest"):
                media_type = "application/manifest+json"
            return FileResponse(candidate, headers=headers, media_type=media_type)
        if "." in Path(path).name:
            # Fehlende Assets (z.B. altes JS-Bundle) als 404 beantworten, nicht mit index.html
            raise HTTPException(status_code=404, detail="Not Found")
    index = dist / "index.html"
    if not index.is_file():
        raise HTTPException(
            status_code=404,
            detail="Frontend-Build fehlt (app/frontend/dist/index.html) – bitte 'npm run build' ausführen.",
        )
    return FileResponse(index, headers={"Cache-Control": "no-cache"})

"""SQLite-Schicht für ScrapeWacht: Schema, Settings, Jobs und Läufe."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any

import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    url         TEXT NOT NULL,
    goal        TEXT NOT NULL DEFAULT '',
    plan_json   TEXT NOT NULL,
    cron        TEXT NOT NULL DEFAULT '',
    enabled     INTEGER NOT NULL DEFAULT 1,
    notify      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    last_run_id INTEGER
);

CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id      INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    status      TEXT NOT NULL,
    trigger     TEXT NOT NULL DEFAULT 'manual',
    error       TEXT,
    duration_ms INTEGER,
    item_count  INTEGER,
    data_json   TEXT,
    diff_json   TEXT,
    warnings_json TEXT,
    screenshot  TEXT,
    http_status INTEGER,
    final_url   TEXT
);

CREATE INDEX IF NOT EXISTS idx_runs_job ON runs(job_id, id DESC);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(config.DB_PATH), timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _migrate(conn: sqlite3.Connection) -> None:
    """Bestehende Datenbanken (v1.0.0) um neue Spalten erweitern – idempotent."""
    job_cols = _columns(conn, "jobs")
    if "notify" not in job_cols:
        conn.execute("ALTER TABLE jobs ADD COLUMN notify INTEGER NOT NULL DEFAULT 1")
    run_cols = _columns(conn, "runs")
    if "warnings_json" not in run_cols:
        conn.execute("ALTER TABLE runs ADD COLUMN warnings_json TEXT")
    if "screenshot" not in run_cols:
        conn.execute("ALTER TABLE runs ADD COLUMN screenshot TEXT")


def init_db() -> None:
    conn = connect()
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.commit()
    finally:
        conn.close()


def mark_stale_runs() -> None:
    """Läufe, die beim letzten Stopp noch 'running' waren, als Fehler markieren."""
    conn = connect()
    try:
        conn.execute(
            "UPDATE runs SET status = 'error', finished_at = ?, error = ? "
            "WHERE status = 'running'",
            (now_iso(), "Lauf durch Neustart abgebrochen"),
        )
        conn.commit()
    finally:
        conn.close()


# ── Settings ─────────────────────────────────────────────────────────────────

def get_setting(key: str) -> str | None:
    conn = connect()
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None
    finally:
        conn.close()


def set_setting(key: str, value: str | None) -> None:
    conn = connect()
    try:
        if value is None:
            conn.execute("DELETE FROM settings WHERE key = ?", (key,))
        else:
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
        conn.commit()
    finally:
        conn.close()


# ── Jobs ─────────────────────────────────────────────────────────────────────

def _job_from_row(row: sqlite3.Row) -> dict[str, Any]:
    job = dict(row)
    try:
        job["plan"] = json.loads(job.pop("plan_json") or "{}")
    except (TypeError, ValueError):
        job["plan"] = {}
    job["enabled"] = bool(job.get("enabled"))
    job["notify"] = bool(job.get("notify", 1))
    return job


def create_job(
    name: str,
    url: str,
    goal: str,
    plan: dict,
    cron: str = "",
    enabled: bool = True,
    notify: bool = True,
) -> dict:
    now = now_iso()
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO jobs(name, url, goal, plan_json, cron, enabled, notify, created_at, updated_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                name, url, goal, json.dumps(plan, ensure_ascii=False), cron,
                1 if enabled else 0, 1 if notify else 0, now, now,
            ),
        )
        conn.commit()
        job_id = cur.lastrowid
    finally:
        conn.close()
    return get_job(job_id)


def get_job(job_id: int) -> dict | None:
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return _job_from_row(row) if row else None
    finally:
        conn.close()


def list_jobs() -> list[dict]:
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT j.*, "
            "  lr.status AS lr_status, lr.item_count AS lr_item_count, "
            "  lr.started_at AS lr_started_at, lr.finished_at AS lr_finished_at, "
            "  lr.diff_json AS lr_diff_json, lr.error AS lr_error "
            "FROM jobs j LEFT JOIN runs lr ON lr.id = j.last_run_id "
            "ORDER BY j.id DESC"
        ).fetchall()
    finally:
        conn.close()
    jobs = []
    for row in rows:
        data = dict(row)
        last_run = None
        if data.get("last_run_id"):
            diff = None
            if data.get("lr_diff_json"):
                try:
                    diff = json.loads(data["lr_diff_json"])
                except ValueError:
                    diff = None
            last_run = {
                "id": data["last_run_id"],
                "status": data.get("lr_status"),
                "item_count": data.get("lr_item_count"),
                "started_at": data.get("lr_started_at"),
                "finished_at": data.get("lr_finished_at"),
                "error": data.get("lr_error"),
                "diff": _compact_diff(diff),
            }
        for key in ("lr_status", "lr_item_count", "lr_started_at", "lr_finished_at", "lr_error", "lr_diff_json"):
            data.pop(key, None)
        data["last_run"] = last_run
        try:
            data["plan"] = json.loads(data.pop("plan_json") or "{}")
        except (TypeError, ValueError):
            data["plan"] = {}
        data["enabled"] = bool(data.get("enabled"))
        data["notify"] = bool(data.get("notify", 1))
        jobs.append(data)
    return jobs


def _compact_diff(diff: dict | None) -> dict | None:
    if not diff:
        return None
    return {
        "first_run": bool(diff.get("first_run")),
        "added_count": diff.get("added_count", 0),
        "removed_count": diff.get("removed_count", 0),
        "changed_count": diff.get("changed_count", 0),
        "same_count": diff.get("same_count", 0),
    }


def update_job(job_id: int, **fields: Any) -> dict | None:
    allowed = {"name", "url", "goal", "cron", "enabled", "last_run_id", "notify"}
    updates = {k: v for k, v in fields.items() if k in allowed}
    if "plan" in fields and fields["plan"] is not None:
        updates["plan_json"] = json.dumps(fields["plan"], ensure_ascii=False)
    for flag in ("enabled", "notify"):
        if flag in updates:
            updates[flag] = 1 if updates[flag] else 0
    if not updates:
        return get_job(job_id)
    updates["updated_at"] = now_iso()
    sets = ", ".join(f"{k} = ?" for k in updates)
    conn = connect()
    try:
        conn.execute(f"UPDATE jobs SET {sets} WHERE id = ?", (*updates.values(), job_id))
        conn.commit()
    finally:
        conn.close()
    return get_job(job_id)


def delete_job(job_id: int) -> bool:
    conn = connect()
    try:
        cur = conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def set_job_last_run(job_id: int, run_id: int) -> None:
    conn = connect()
    try:
        conn.execute("UPDATE jobs SET last_run_id = ? WHERE id = ?", (run_id, job_id))
        conn.commit()
    finally:
        conn.close()


# ── Läufe ────────────────────────────────────────────────────────────────────

def _run_meta(row: sqlite3.Row) -> dict:
    data = dict(row)
    raw_diff = data.pop("diff_json", None)
    data.pop("data_json", None)
    raw_warnings = data.pop("warnings_json", None)
    screenshot = data.pop("screenshot", None)
    diff = None
    if raw_diff:
        try:
            diff = json.loads(raw_diff)
        except ValueError:
            diff = None
    try:
        data["warnings"] = json.loads(raw_warnings) if raw_warnings else []
    except ValueError:
        data["warnings"] = []
    data["has_screenshot"] = bool(screenshot)
    data["diff"] = _compact_diff(diff)
    return data


def _run_full(row: sqlite3.Row) -> dict:
    data = dict(row)
    raw_data = data.pop("data_json", None)
    raw_diff = data.pop("diff_json", None)
    raw_warnings = data.pop("warnings_json", None)
    screenshot = data.pop("screenshot", None)
    try:
        data["data"] = json.loads(raw_data) if raw_data else []
    except ValueError:
        data["data"] = []
    try:
        data["diff"] = json.loads(raw_diff) if raw_diff else None
    except ValueError:
        data["diff"] = None
    try:
        data["warnings"] = json.loads(raw_warnings) if raw_warnings else []
    except ValueError:
        data["warnings"] = []
    data["screenshot"] = screenshot or None
    data["has_screenshot"] = bool(screenshot)
    return data


def create_run(job_id: int, trigger: str = "manual") -> int:
    conn = connect()
    try:
        cur = conn.execute(
            "INSERT INTO runs(job_id, started_at, status, trigger) VALUES(?, ?, 'running', ?)",
            (job_id, now_iso(), trigger),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def finish_run(
    run_id: int,
    status: str,
    *,
    error: str | None = None,
    data: list | None = None,
    diff: dict | None = None,
    duration_ms: int | None = None,
    http_status: int | None = None,
    final_url: str | None = None,
    item_count: int | None = None,
    warnings: list | None = None,
    screenshot: str | None = None,
) -> None:
    conn = connect()
    try:
        conn.execute(
            "UPDATE runs SET finished_at = ?, status = ?, error = ?, duration_ms = ?, "
            "item_count = ?, data_json = ?, diff_json = ?, warnings_json = ?, screenshot = ?, "
            "http_status = ?, final_url = ? WHERE id = ?",
            (
                now_iso(),
                status,
                error,
                duration_ms,
                item_count,
                json.dumps(data, ensure_ascii=False) if data is not None else None,
                json.dumps(diff, ensure_ascii=False) if diff is not None else None,
                json.dumps(warnings, ensure_ascii=False) if warnings else None,
                screenshot,
                http_status,
                final_url,
                run_id,
            ),
        )
        job_id = conn.execute("SELECT job_id FROM runs WHERE id = ?", (run_id,)).fetchone()
        if job_id:
            conn.execute(
                "DELETE FROM runs WHERE job_id = ? AND id NOT IN "
                "(SELECT id FROM runs WHERE job_id = ? ORDER BY id DESC LIMIT ?)",
                (job_id[0], job_id[0], config.MAX_RUN_HISTORY_PER_JOB),
            )
        conn.commit()
    finally:
        conn.close()


def get_run(run_id: int) -> dict | None:
    conn = connect()
    try:
        row = conn.execute(
            "SELECT r.*, j.name AS job_name, j.url AS job_url, j.plan_json AS plan_json "
            "FROM runs r JOIN jobs j ON j.id = r.job_id WHERE r.id = ?",
            (run_id,),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    run = _run_full(row)
    try:
        run["plan"] = json.loads(run.pop("plan_json") or "{}")
    except ValueError:
        run["plan"] = {}
    return run


def list_runs(job_id: int, limit: int = 30) -> list[dict]:
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT * FROM runs WHERE job_id = ? ORDER BY id DESC LIMIT ?",
            (job_id, max(1, min(limit, 200))),
        ).fetchall()
    finally:
        conn.close()
    result = []
    for row in rows:
        meta = _run_meta(row)
        # Laufzeit-Details für die Historie kompakt mitgeben
        diff = meta.get("diff") or {}
        meta["diff"] = diff
        result.append(meta)
    return result


def latest_run(job_id: int) -> dict | None:
    conn = connect()
    try:
        row = conn.execute(
            "SELECT r.*, j.name AS job_name, j.url AS job_url, j.plan_json AS plan_json "
            "FROM runs r JOIN jobs j ON j.id = r.job_id WHERE r.job_id = ? "
            "ORDER BY r.id DESC LIMIT 1",
            (job_id,),
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    run = _run_full(row)
    try:
        run["plan"] = json.loads(run.pop("plan_json") or "{}")
    except ValueError:
        run["plan"] = {}
    return run


def latest_ok_run(job_id: int, before_run_id: int | None = None) -> dict | None:
    conn = connect()
    try:
        if before_run_id is not None:
            row = conn.execute(
                "SELECT * FROM runs WHERE job_id = ? AND status = 'ok' AND id < ? "
                "ORDER BY id DESC LIMIT 1",
                (job_id, before_run_id),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM runs WHERE job_id = ? AND status = 'ok' ORDER BY id DESC LIMIT 1",
                (job_id,),
            ).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    run = _run_full(row)
    try:
        items = run.get("data") or []
        run["data"] = items
    except Exception:
        pass
    return run


def stats() -> dict:
    conn = connect()
    try:
        jobs = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        runs = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
        errors = conn.execute("SELECT COUNT(*) FROM runs WHERE status = 'error'").fetchone()[0]
        last_ok = conn.execute(
            "SELECT finished_at FROM runs WHERE status = 'ok' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    finally:
        conn.close()
    return {"jobs": jobs, "runs": runs, "errors": errors, "last_ok_at": last_ok[0] if last_ok else None}

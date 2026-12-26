"""Backend-Tests für ScrapeWacht (pytest, ohne Netzwerk)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app" / "backend"))

_TMP = Path(tempfile.mkdtemp(prefix="scrapewacht-test-"))
os.environ["SCRAPEWACHT_DB"] = str(_TMP / "test.db")
os.environ["SCRAPEWACHT_SCREENSHOTS"] = str(_TMP / "screenshots")
os.environ["SCRAPEWACHT_DIST"] = str(ROOT / "app" / "frontend" / "dist")
os.environ.setdefault("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")

from fastapi.testclient import TestClient  # noqa: E402

import ai_plan  # noqa: E402
import browserless  # noqa: E402
import config  # noqa: E402
import db  # noqa: E402
import extract  # noqa: E402
import main as app_main  # noqa: E402
import notify  # noqa: E402
import openrouter  # noqa: E402
import scheduler  # noqa: E402
import settings_store  # noqa: E402


# ── Fixtures ─────────────────────────────────────────────────────────────────

SHOP_PLAN = {
    "summary": "Produkte mit Preis und Link",
    "item_selector": "article.product",
    "fields": [
        {"name": "titel", "selector": "h2", "attr": "text", "type": "text"},
        {"name": "preis", "selector": ".price", "attr": "text", "type": "price"},
        {"name": "link", "selector": "a.detail", "attr": "href", "type": "url"},
    ],
    "key_field": "titel",
    "wait_ms": 0,
    "wait_selector": "",
}


def shop_html(prices: dict[str, str] | None = None, *, extra_product: str | None = None) -> str:
    prices = prices or {
        "Kaffeemaschine": "1.299,00 €",
        "Wasserkocher": "89,90 €",
        "Toaster": "12.50 €",
    }
    cards = []
    for name, price in prices.items():
        cards.append(
            f'<article class="product" data-sku="{name.lower()}">'
            f"<h2>{name}</h2>"
            f'<span class="price">{price}</span>'
            f'<a class="detail" href="/p/{name.lower()}">Details</a>'
            f"</article>"
        )
    if extra_product:
        cards.append(
            f'<article class="product"><h2>{extra_product}</h2>'
            f'<span class="price">5,00 €</span><a class="detail" href="/p/extra">Details</a></article>'
        )
    return (
        "<html><head><title>Shop</title>"
        "<script>var tracking = '" + ("x" * 5000) + "';</script>"
        "<style>.product{color:red}</style></head><body>"
        '<div class="cookie-banner" style="display:none" onclick="evil()">Cookies</div>'
        '<main id="produkte">' + "".join(cards) + "</main>"
        "<footer>" + "".join(f"<p>Footer {i}</p>" for i in range(25)) + "</footer>"
        "</body></html>"
    )


SHOP_PAGE = shop_html()


@pytest.fixture(scope="module")
def client():
    with TestClient(app_main.app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def reset_state(client):
    conn = db.connect()
    try:
        conn.execute("DELETE FROM runs")
        conn.execute("DELETE FROM jobs")
        conn.execute("DELETE FROM settings")
        conn.commit()
    finally:
        conn.close()
    scheduler.reload_all()
    yield
    scheduler.reload_all()


def configure_settings(client, *, key="sk-test-123456", token="testtoken"):
    resp = client.put(
        "/api/settings",
        json={
            "browserless_url": "http://browserless.local:3000",
            "browserless_token": token,
            "openrouter_api_key": key,
            "openrouter_model": "mock/model-x",
        },
    )
    assert resp.status_code == 200
    return resp.json()


def create_job(client, **overrides):
    payload = {
        "name": "Shop Preise",
        "url": "https://shop.example/produkte",
        "goal": "Alle Produkte und Preise",
        "plan": SHOP_PLAN,
        "cron": "",
    }
    payload.update(overrides)
    return client.post("/api/jobs", json=payload)


def fake_fetch(html_ref: dict, calls: list | None = None):
    async def _fake(base_url, token, target_url, *, wait_ms=0, wait_selector="", timeout=None):
        if calls is not None:
            calls.append({"url": target_url, "wait_ms": wait_ms, "wait_selector": wait_selector})
        return {"html": html_ref["html"], "final_url": html_ref.get("final_url", target_url), "http_status": 200}
    return _fake


# ── Parser & Extraktion ──────────────────────────────────────────────────────

def test_parse_price():
    cases = {
        "1.299,00 €": 1299.0,
        "€ 12.99": 12.99,
        "89,- €": 89.0,
        "1,299.00": 1299.0,
        "0,99 €": 0.99,
        "1.299 €": 1299.0,
        "1 299,00 €": 1299.0,
        "12.50": 12.5,
        "1.299.999,50 EUR": 1299999.5,
        "ab 49 €": 49.0,
        "kostenlos": None,
        "": None,
        None: None,
    }
    for raw, expected in cases.items():
        assert extract.parse_price(raw) == expected, raw


def test_parse_number():
    assert extract.parse_number("1.234") == 1234.0
    assert extract.parse_number("12,5") == 12.5
    assert extract.parse_number("1,234.5") == 1234.5
    assert extract.parse_number("keine Zahl") is None


def test_prune_html_cleans_noise_and_limits():
    pruned = extract.prune_html(SHOP_PAGE, max_chars=42000)
    assert "<script" not in pruned
    assert "tracking" not in pruned
    assert "onclick" not in pruned
    assert 'style="display:none"' not in pruned
    assert 'class="product"' in pruned
    assert 'data-sku="kaffeemaschine"' in pruned
    # Footer mit 25 gleichen Kindern wird eingedampft
    assert pruned.count("Footer ") <= 8
    assert "Kaffeemaschine" in pruned
    # Harte Kürzung
    tiny = extract.prune_html(SHOP_PAGE, max_chars=200)
    assert len(tiny) <= 230
    assert "gekürzt" in tiny


def test_validate_plan_normalizes_and_rejects():
    with pytest.raises(extract.PlanError):
        extract.validate_plan({"fields": []})
    with pytest.raises(extract.PlanError):
        extract.validate_plan({"fields": [{"name": "x", "selector": "div["}]})
    with pytest.raises(extract.PlanError):
        extract.validate_plan({"item_selector": "div[", "fields": [{"name": "x", "selector": "h2"}]})
    plan = extract.validate_plan(
        {
            "item_selector": "article.product",
            "fields": [
                {"name": "Preis €", "selector": ".price", "type": "price"},
                {"name": "Preis €", "selector": ".old", "type": "text"},
                {"name": "Link", "selector": "a", "attr": "href", "type": "url"},
            ],
            "key_field": "gibtsnicht",
            "wait_ms": 999999,
            "max_items": 10000,
        }
    )
    assert [f["name"] for f in plan["fields"]] == ["preis", "preis_2", "link"]
    assert plan["key_field"] == "preis"
    assert plan["wait_ms"] == 15000
    assert plan["max_items"] == 500
    assert plan["fields"][1]["attr"] == "text"


def test_extract_items_shop():
    result = extract.extract_items(SHOP_PAGE, SHOP_PLAN, base_url="https://shop.example/produkte")
    assert result["total_found"] == 3
    assert result["warnings"] == []
    items = result["items"]
    assert [i["titel"] for i in items] == ["Kaffeemaschine", "Wasserkocher", "Toaster"]
    assert items[0]["preis"] == 1299.0
    assert items[1]["preis"] == 89.9
    assert items[2]["preis"] == 12.5
    assert items[0]["link"] == "https://shop.example/p/kaffeemaschine"


def test_extract_items_missing_field_and_single_record():
    html = (
        '<html><body><article class="product"><h2>A</h2></article>'
        '<article class="product"><h2>B</h2><span class="price">5,00 €</span></article></body></html>'
    )
    result = extract.extract_items(html, SHOP_PLAN)
    assert result["items"][0]["preis"] is None
    assert result["items"][1]["preis"] == 5.0

    single = extract.extract_items(
        '<html><body><h1 class="t">Titel</h1><span class="p">19,99 €</span></body></html>',
        {
            "item_selector": "",
            "fields": [
                {"name": "titel", "selector": "h1.t", "attr": "text", "type": "text"},
                {"name": "preis", "selector": ".p", "attr": "text", "type": "price"},
            ],
        },
    )
    assert single["items"] == [{"titel": "Titel", "preis": 19.99}]


def test_extract_items_empty_selector_warns():
    result = extract.extract_items("<html><body><p>leer</p></body></html>", SHOP_PLAN)
    assert result["items"] == []
    assert any("0 Elemente" in w for w in result["warnings"])


def test_diff_items():
    old = [
        {"titel": "A", "preis": 10.0},
        {"titel": "B", "preis": 20.0},
        {"titel": "C", "preis": 30.0},
    ]
    new = [
        {"titel": "A", "preis": 9.5},
        {"titel": "B", "preis": 20.0},
        {"titel": "D", "preis": 40.0},
    ]
    diff = extract.diff_items(old, new, "titel")
    assert diff["changed_count"] == 1
    assert diff["added_count"] == 1
    assert diff["removed_count"] == 1
    assert diff["same_count"] == 1
    assert diff["changed"][0]["key"] == "A"
    assert diff["changed"][0]["fields"]["preis"] == {"old": 10.0, "new": 9.5}
    assert diff["added"][0]["titel"] == "D"
    assert diff["removed"][0]["titel"] == "C"

    first = extract.diff_items(None, new, "titel")
    assert first["first_run"] and first["added_count"] == 3 and first["changed_count"] == 0

    # Doppelte Schlüssel werden durchnummeriert
    dup_old = [{"titel": "X", "preis": 1.0}, {"titel": "X", "preis": 2.0}]
    dup_new = [{"titel": "X", "preis": 1.0}, {"titel": "X", "preis": 3.0}]
    dup_diff = extract.diff_items(dup_old, dup_new, "titel")
    assert dup_diff["changed_count"] == 1
    assert dup_diff["added_count"] == 0 and dup_diff["removed_count"] == 0


# ── KI-Plan ──────────────────────────────────────────────────────────────────

def test_parse_json_content_variants():
    assert ai_plan.parse_json_content('```json\n{"a": 1}\n```') == {"a": 1}
    assert ai_plan.parse_json_content('Hier der Plan:\n{"a": 2}\nDanke') == {"a": 2}
    with pytest.raises(extract.PlanError):
        ai_plan.parse_json_content("kein json")
    with pytest.raises(extract.PlanError):
        ai_plan.parse_json_content("")


def test_normalize_ai_plan_problem_and_fields():
    with pytest.raises(extract.PlanError) as info:
        ai_plan.normalize_ai_plan({"problem": "Captcha im Weg", "fields": []})
    assert "Captcha" in str(info.value)
    with pytest.raises(extract.PlanError):
        ai_plan.normalize_ai_plan({"fields": []})
    plan = ai_plan.normalize_ai_plan(
        {
            "summary": "Test",
            "item_selector": "article.product",
            "fields": [{"name": "Titel", "selector": "h2"}],
            "key_field": "Titel",
            "wait_ms": None,
            "wait_selector": None,
            "max_items": None,
        }
    )
    assert plan["key_field"] == "titel"
    assert plan["wait_ms"] == 0 and plan["wait_selector"] == ""


def test_generate_plan_calls_openrouter(monkeypatch):
    captured = {}

    async def fake_chat(api_key, model, messages, **kwargs):
        captured["api_key"] = api_key
        captured["model"] = model
        captured["messages"] = messages
        return {
            "content": json.dumps(
                {
                    "summary": "Produkte",
                    "item_selector": "article.product",
                    "fields": [{"name": "titel", "selector": "h2"}, {"name": "preis", "selector": ".price", "type": "price"}],
                    "key_field": "titel",
                    "wait_ms": 500,
                    "wait_selector": "",
                }
            ),
            "model": "mock/model-x",
            "usage": {"total_tokens": 123},
        }

    monkeypatch.setattr(openrouter, "chat", fake_chat)
    import asyncio

    result = asyncio.run(
        ai_plan.generate_plan(SHOP_PAGE, "https://shop.example", "Preise holen", api_key="k", model="m")
    )
    assert captured["api_key"] == "k"
    assert captured["model"] == "m"
    assert "Preise holen" in captured["messages"][1]["content"]
    assert result["plan"]["item_selector"] == "article.product"
    assert result["plan"]["fields"][1]["type"] == "price"
    assert result["meta"]["usage"]["total_tokens"] == 123
    assert "<script" not in captured["messages"][1]["content"]


# ── API: Settings ────────────────────────────────────────────────────────────

def test_health_and_meta(client):
    health = client.get("/health").json()
    assert health["status"] == "ok" and health["app"] == "scrapewacht"
    meta = client.get("/api/meta").json()
    assert meta["app"] == "ScrapeWacht"
    assert meta["settings"]["browserless_configured"] is False
    assert len(meta["examples"]) >= 3


def test_settings_update_mask_and_clear(client):
    data = configure_settings(client)
    assert data["browserless_configured"] is True
    assert data["openrouter_configured"] is True
    assert data["browserless_token_set"] is True
    assert data["browserless_token_hint"].endswith("oken")
    assert "testtoken" not in json.dumps(data)
    assert data["openrouter_api_key_hint"].endswith("3456")
    assert "sk-test-123456" not in json.dumps(data)
    assert data["browserless_url"] == "http://browserless.local:3000"

    # Leere Strings ändern nichts
    unchanged = client.put("/api/settings", json={"browserless_token": "", "openrouter_api_key": ""}).json()
    assert unchanged["browserless_token_set"] is True and unchanged["openrouter_api_key_set"] is True

    cleared = client.put(
        "/api/settings", json={"clear_browserless_token": True, "clear_openrouter_api_key": True}
    ).json()
    assert cleared["browserless_token_set"] is False
    assert cleared["openrouter_api_key_set"] is False
    assert cleared["browserless_configured"] is False

    bad = client.put("/api/settings", json={"browserless_url": "ftp://x"})
    assert bad.status_code == 400


def test_settings_test_endpoints(client, monkeypatch):
    assert client.post("/api/settings/test/browserless").status_code == 412
    assert client.post("/api/settings/test/openrouter").status_code == 412
    configure_settings(client)

    async def fake_bl(base_url, token):
        return {"ok": True, "latency_ms": 12, "url": base_url}

    async def fake_bl_fail(base_url, token):
        raise browserless.BrowserlessError("Token abgelehnt")

    monkeypatch.setattr(browserless, "test_connection", fake_bl)
    assert client.post("/api/settings/test/browserless").json()["ok"] is True
    monkeypatch.setattr(browserless, "test_connection", fake_bl_fail)
    failed = client.post("/api/settings/test/browserless")
    assert failed.status_code == 200 and failed.json() == {"ok": False, "error": "Token abgelehnt"}

    async def fake_or(key):
        return {"ok": True, "label": "mock-key", "limit": None, "usage": 0, "is_free_tier": True}

    monkeypatch.setattr(openrouter, "test_key", fake_or)
    assert client.post("/api/settings/test/openrouter").json()["ok"] is True


def test_models_endpoint(client, monkeypatch):
    async def fake_models(refresh=False):
        return [{"id": "mock/model-x", "name": "Mock X", "context_length": 1000}]

    monkeypatch.setattr(openrouter, "list_models", fake_models)
    data = client.get("/api/models").json()
    assert data["count"] == 1 and data["models"][0]["id"] == "mock/model-x"

    async def boom(refresh=False):
        raise openrouter.OpenRouterError("Modellliste kaputt")

    monkeypatch.setattr(openrouter, "list_models", boom)
    assert client.get("/api/models?refresh=true").status_code == 502


# ── API: Jobs ────────────────────────────────────────────────────────────────

def test_job_crud_and_validation(client):
    assert create_job(client, url="nope").status_code == 400
    assert create_job(client, cron="* * *").status_code == 400
    assert create_job(client, cron="99 99 * * *").status_code == 400
    assert create_job(client, plan={"fields": []}).status_code == 422

    created = create_job(client, cron="0 6 * * *")
    assert created.status_code == 201
    job = created.json()
    assert job["name"] == "Shop Preise"
    assert job["next_run"] is not None
    assert job["fields"] == [
        {"name": "titel", "type": "text"},
        {"name": "preis", "type": "price"},
        {"name": "link", "type": "url"},
    ]

    assert len(client.get("/api/jobs").json()) == 1
    assert client.get(f"/api/jobs/{job['id']}").json()["id"] == job["id"]
    assert client.get("/api/jobs/99999").status_code == 404

    patched = client.patch(
        f"/api/jobs/{job['id']}",
        json={"name": "Neuer Name", "cron": "", "enabled": False, "plan": {**SHOP_PLAN, "wait_ms": 800}},
    ).json()
    assert patched["name"] == "Neuer Name"
    assert patched["cron"] == ""
    assert patched["enabled"] is False
    assert patched["next_run"] is None
    assert patched["plan"]["wait_ms"] == 800

    bad_patch = client.patch(f"/api/jobs/{job['id']}", json={"cron": "x y z"})
    assert bad_patch.status_code == 400

    assert client.delete(f"/api/jobs/{job['id']}").json() == {"ok": True}
    assert client.get("/api/jobs").json() == []
    assert client.delete(f"/api/jobs/{job['id']}").status_code == 404


def test_job_default_name(client):
    resp = create_job(client, name="", url="https://beispiel.de/produkte/neu")
    assert resp.status_code == 201
    assert resp.json()["name"] == "beispiel.de/produkte/neu"


# ── API: Läufe + Diff + Export ───────────────────────────────────────────────

def test_run_flow_with_diff_and_export(client, monkeypatch):
    configure_settings(client)
    state = {"html": shop_html()}
    monkeypatch.setattr(browserless, "fetch_content", fake_fetch(state))
    job = create_job(client).json()

    first = client.post(f"/api/jobs/{job['id']}/run")
    assert first.status_code == 200
    run1 = first.json()
    assert run1["status"] == "ok"
    assert run1["item_count"] == 3
    assert run1["trigger"] == "manual"
    assert run1["diff"]["first_run"] is True
    assert run1["diff"]["added_count"] == 3
    assert run1["data"][0]["preis"] == 1299.0

    # Zweiter Lauf: Preis geändert, ein Produkt weg, ein neues da
    state["html"] = shop_html(
        prices={"Kaffeemaschine": "1.249,00 €", "Wasserkocher": "89,90 €"}, extra_product="Mixer"
    )
    run2 = client.post(f"/api/jobs/{job['id']}/run").json()
    assert run2["status"] == "ok"
    diff = run2["diff"]
    assert diff["first_run"] is False
    assert diff["changed_count"] == 1
    assert diff["changed"][0]["key"] == "Kaffeemaschine"
    assert diff["changed"][0]["fields"]["preis"] == {"old": 1299.0, "new": 1249.0}
    assert diff["added_count"] == 1 and diff["added"][0]["titel"] == "Mixer"
    assert diff["removed_count"] == 1 and diff["removed"][0]["titel"] == "Toaster"
    assert diff["same_count"] == 1

    runs = client.get(f"/api/jobs/{job['id']}/runs").json()
    assert [r["id"] for r in runs] == [run2["id"], run1["id"]]
    assert runs[0]["diff"]["changed_count"] == 1
    latest = client.get(f"/api/jobs/{job['id']}/latest").json()
    assert latest["id"] == run2["id"]

    detail = client.get(f"/api/jobs/{job['id']}").json()
    assert detail["last_run"]["id"] == run2["id"]
    assert detail["last_run"]["diff"]["changed_count"] == 1

    csv_resp = client.get(f"/api/runs/{run2['id']}/export?format=csv")
    assert csv_resp.status_code == 200
    text = csv_resp.content.decode("utf-8-sig")
    assert "titel,preis,link" in text.splitlines()[0]
    assert "Kaffeemaschine,1249.0" in text
    assert "attachment" in csv_resp.headers["content-disposition"]

    json_resp = client.get(f"/api/runs/{run2['id']}/export?format=json")
    assert json_resp.status_code == 200
    payload = json.loads(json_resp.content)
    assert payload["run_id"] == run2["id"] and len(payload["items"]) == 3
    assert client.get(f"/api/runs/{run2['id']}/export?format=xml").status_code == 400
    assert client.get("/api/runs/99999").status_code == 404


def test_run_error_then_recovery_keeps_last_ok_for_diff(client, monkeypatch):
    configure_settings(client)
    state = {"html": shop_html()}
    monkeypatch.setattr(browserless, "fetch_content", fake_fetch(state))
    job = create_job(client).json()
    ok1 = client.post(f"/api/jobs/{job['id']}/run").json()
    assert ok1["status"] == "ok"

    async def failing(*args, **kwargs):
        raise browserless.BrowserlessError("Browserless nicht erreichbar")

    monkeypatch.setattr(browserless, "fetch_content", failing)
    failed = client.post(f"/api/jobs/{job['id']}/run").json()
    assert failed["status"] == "error"
    assert "nicht erreichbar" in failed["error"]
    assert failed["data"] == []
    assert client.get(f"/api/runs/{failed['id']}/export?format=csv").status_code == 422

    monkeypatch.setattr(browserless, "fetch_content", fake_fetch(state))
    ok2 = client.post(f"/api/jobs/{job['id']}/run").json()
    assert ok2["status"] == "ok"
    assert ok2["diff"]["first_run"] is False
    assert ok2["diff"]["changed_count"] == 0
    assert ok2["diff"]["same_count"] == 3


def test_run_without_browserless_creates_error_run(client):
    job = create_job(client).json()
    run = client.post(f"/api/jobs/{job['id']}/run").json()
    assert run["status"] == "error"
    assert "nicht konfiguriert" in run["error"]


def test_run_unknown_job(client):
    assert client.post("/api/jobs/12345/run").status_code == 404


# ── API: Vorschau, Extraktion, Quick ─────────────────────────────────────────

def _mock_ai(plan):
    calls = []

    async def fake_generate(html, url, goal, *, api_key, model, feedback="", previous_plan=None, max_html_chars=None):
        calls.append({"goal": goal, "feedback": feedback, "previous_plan": previous_plan})
        return {
            "plan": plan,
            "meta": {"model": model, "usage": {"total_tokens": 50}, "html_chars": len(html), "ai_summary": "KI-Zusammenfassung"},
        }

    return fake_generate, calls


def test_preview_requires_config(client, monkeypatch):
    monkeypatch.setattr(browserless, "fetch_content", fake_fetch({"html": SHOP_PAGE}))
    resp = client.post("/api/preview", json={"url": "https://shop.example", "goal": "Preise"})
    assert resp.status_code == 412
    configure_settings(client)
    bad = client.post("/api/preview", json={"url": "https://shop.example", "goal": ""})
    assert bad.status_code == 400
    assert client.post("/api/preview", json={"url": "keine-url", "goal": "Preise"}).status_code == 400


def test_preview_success_and_retry(client, monkeypatch):
    configure_settings(client)
    calls = []
    monkeypatch.setattr(browserless, "fetch_content", fake_fetch({"html": SHOP_PAGE}, calls))

    bad_plan = {**SHOP_PLAN, "item_selector": "div.gibtsnicht"}
    good_plan = dict(SHOP_PLAN)
    responses = [bad_plan, good_plan]
    generate_calls = []

    async def fake_generate(html, url, goal, *, api_key, model, feedback="", previous_plan=None, max_html_chars=None):
        generate_calls.append({"feedback": feedback, "previous_plan": previous_plan})
        plan = responses[len(generate_calls) - 1]
        return {
            "plan": plan,
            "meta": {"model": model, "usage": {"total_tokens": 77}, "html_chars": len(html), "ai_summary": "Zusammenfassung"},
        }

    monkeypatch.setattr(ai_plan, "generate_plan", fake_generate)
    resp = client.post("/api/preview", json={"url": "https://shop.example", "goal": "Alle Preise"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["attempts"] == 2
    assert data["item_count"] == 3
    assert data["items"][0]["titel"] == "Kaffeemaschine"
    assert data["plan"]["item_selector"] == "article.product"
    assert data["summary"] == "Zusammenfassung"
    assert data["model"] == "mock/model-x"
    assert len(generate_calls) == 2
    assert "0 Einträge" in generate_calls[1]["feedback"]
    assert generate_calls[1]["previous_plan"] == bad_plan
    assert calls[0]["url"] == "https://shop.example"


def test_preview_ai_problem_returns_422(client, monkeypatch):
    configure_settings(client)
    monkeypatch.setattr(browserless, "fetch_content", fake_fetch({"html": SHOP_PAGE}))

    async def fake_generate(*args, **kwargs):
        raise extract.PlanError("Die Seite zeigt ein Cookie-Banner ohne Daten.")

    monkeypatch.setattr(ai_plan, "generate_plan", fake_generate)
    resp = client.post("/api/preview", json={"url": "https://shop.example", "goal": "Preise"})
    assert resp.status_code == 422
    assert "Cookie-Banner" in resp.json()["detail"]


def test_extract_endpoint(client, monkeypatch):
    configure_settings(client)
    calls = []
    monkeypatch.setattr(browserless, "fetch_content", fake_fetch({"html": SHOP_PAGE}, calls))
    resp = client.post("/api/extract", json={"url": "https://shop.example", "plan": {**SHOP_PLAN, "wait_ms": 700, "wait_selector": "#produkte"}})
    assert resp.status_code == 200
    data = resp.json()
    assert data["item_count"] == 3
    assert calls[0]["wait_ms"] == 700 and calls[0]["wait_selector"] == "#produkte"
    bad = client.post("/api/extract", json={"url": "https://shop.example", "plan": {"fields": []}})
    assert bad.status_code == 422


def test_quick_endpoint_saves_optional_job(client, monkeypatch):
    configure_settings(client)
    monkeypatch.setattr(browserless, "fetch_content", fake_fetch({"html": SHOP_PAGE}))
    fake_generate, _ = _mock_ai(dict(SHOP_PLAN))
    monkeypatch.setattr(ai_plan, "generate_plan", fake_generate)

    quick = client.post("/api/quick", json={"url": "https://shop.example", "goal": "Alle Preise"}).json()
    assert quick["item_count"] == 3 and "job_id" not in quick
    assert client.get("/api/jobs").json() == []

    saved = client.post(
        "/api/quick",
        json={"url": "https://shop.example", "goal": "Alle Preise", "save": True, "cron": "0 */6 * * *", "name": "Shop"},
    ).json()
    assert "job_id" in saved
    jobs = client.get("/api/jobs").json()
    assert len(jobs) == 1 and jobs[0]["name"] == "Shop" and jobs[0]["cron"] == "0 */6 * * *"
    assert jobs[0]["next_run"] is not None


# ── Scheduler ────────────────────────────────────────────────────────────────

def test_cron_validation_and_sync(client):
    assert scheduler.validate_cron("") == ""
    assert scheduler.validate_cron(" 0  6 * * * ") == "0 6 * * *"
    with pytest.raises(ValueError):
        scheduler.validate_cron("* * *")
    with pytest.raises(ValueError):
        scheduler.validate_cron("61 * * * *")
    job = create_job(client, cron="*/15 * * * *").json()
    assert scheduler.next_run_for(job["id"]) is not None
    client.patch(f"/api/jobs/{job['id']}", json={"enabled": False})
    assert scheduler.next_run_for(job["id"]) is None
    client.patch(f"/api/jobs/{job['id']}", json={"enabled": True})
    assert scheduler.next_run_for(job["id"]) is not None
    client.delete(f"/api/jobs/{job['id']}")
    assert scheduler.next_run_for(job["id"]) is None


# ── Frontend/PWA-Auslieferung ────────────────────────────────────────────────

def test_frontend_serving(client):
    dist = ROOT / "app" / "frontend" / "dist"
    if not (dist / "index.html").is_file():
        pytest.skip("Frontend noch nicht gebaut")
    index = client.get("/")
    assert index.status_code == 200 and "text/html" in index.headers["content-type"]
    assert client.get("/manifest.webmanifest").headers["content-type"].startswith("application/manifest+json")
    assert client.get("/manifest.webmanifest").headers.get("cache-control") == "no-cache"
    assert client.get("/sw.js").headers.get("cache-control") == "no-cache"
    deep = client.get("/job/123")
    assert deep.status_code == 200 and "text/html" in deep.headers["content-type"]
    assert client.get("/api/gibtsnicht").status_code == 404
    assert client.get("/assets/gibtsnicht.js").status_code == 404
    assert client.get("/icons/gibtsnicht.png").status_code == 404
    assert client.get("/%2e%2e/%2e%2e/app/backend/main.py").status_code == 404


# ── Benachrichtigungen, Warnings, Screenshot, Limits, Migration ──────────────

def test_notifications_settings_and_test_endpoint(client, monkeypatch):
    assert client.post("/api/settings/test/notify").status_code == 412
    data = client.put(
        "/api/settings",
        json={
            "telegram_bot_token": "123456:ABCDEF-test",
            "telegram_chat_id": "-100999",
            "ntfy_url": "https://ntfy.example/",
            "ntfy_topic": "mein-topic",
        },
    ).json()
    assert data["telegram_configured"] is True and data["ntfy_configured"] is True
    assert data["notifications_configured"] is True
    assert data["telegram_bot_token_set"] is True
    assert data["telegram_chat_id"] == "-100999"
    assert data["ntfy_url"] == "https://ntfy.example"
    assert data["ntfy_topic"] == "mein-topic"
    assert data["telegram_bot_token_hint"] == "…test"
    dumped = json.dumps(data)
    assert "ABCDEF-test" not in dumped and "mein-topic" in dumped

    assert client.put("/api/settings", json={"ntfy_url": "ftp://x"}).status_code == 400
    assert client.put("/api/settings", json={"ntfy_url": "kein-url"}).status_code == 400

    sent = {}

    async def fake_tg(base_url, token, chat_id, text):
        sent["telegram"] = {"base_url": base_url, "token": token, "chat_id": chat_id, "text": text}

    async def fake_ntfy(base_url, topic, text):
        sent["ntfy"] = {"base_url": base_url, "topic": topic, "text": text}

    monkeypatch.setattr(notify, "send_telegram", fake_tg)
    monkeypatch.setattr(notify, "send_ntfy", fake_ntfy)
    res = client.post("/api/settings/test/notify").json()
    assert res["ok"] is True
    assert res["results"]["telegram"] == {"ok": True} and res["results"]["ntfy"] == {"ok": True}
    assert "Testnachricht" in sent["telegram"]["text"] and "Testnachricht" in sent["ntfy"]["text"]
    assert sent["telegram"]["base_url"] == config.TELEGRAM_BASE_URL
    assert sent["telegram"]["token"] == "123456:ABCDEF-test" and sent["telegram"]["chat_id"] == "-100999"
    assert sent["ntfy"] == {"base_url": "https://ntfy.example", "topic": "mein-topic", "text": sent["ntfy"]["text"]}

    async def fail_tg(*args, **kwargs):
        raise notify.NotifyError("Telegram down")

    monkeypatch.setattr(notify, "send_telegram", fail_tg)
    res2 = client.post("/api/settings/test/notify").json()
    assert res2["ok"] is True
    assert res2["results"]["telegram"] == {"ok": False, "error": "Telegram down"}
    assert res2["results"]["ntfy"]["ok"] is True

    cleared = client.put(
        "/api/settings",
        json={"clear_telegram_bot_token": True, "ntfy_url": "", "ntfy_topic": ""},
    ).json()
    assert cleared["telegram_configured"] is False
    assert cleared["ntfy_configured"] is False
    assert cleared["notifications_configured"] is False
    assert client.post("/api/settings/test/notify").status_code == 412


def test_notifications_on_changes_errors_and_toggle(client, monkeypatch):
    configure_settings(client)
    client.put(
        "/api/settings",
        json={
            "telegram_bot_token": "tok-12345678",
            "telegram_chat_id": "42",
            "ntfy_url": "https://ntfy.example",
            "ntfy_topic": "wacht",
        },
    )
    sent: list[tuple[str, str]] = []

    async def fake_tg(base_url, token, chat_id, text):
        sent.append(("telegram", text))

    async def fake_ntfy(base_url, topic, text):
        sent.append(("ntfy", text))

    monkeypatch.setattr(notify, "send_telegram", fake_tg)
    monkeypatch.setattr(notify, "send_ntfy", fake_ntfy)

    state = {"html": shop_html()}
    monkeypatch.setattr(browserless, "fetch_content", fake_fetch(state))
    job = create_job(client).json()
    assert job["notify"] is True

    r1 = client.post(f"/api/jobs/{job['id']}/run").json()
    assert r1["status"] == "ok" and sent == []  # Erstlauf: kein Alarm

    state["html"] = shop_html(
        prices={"Kaffeemaschine": "1.249,00 €", "Wasserkocher": "89,90 €", "Toaster": "12.50 €"}
    )
    r2 = client.post(f"/api/jobs/{job['id']}/run").json()
    assert r2["diff"]["changed_count"] == 1
    assert [channel for channel, _ in sent] == ["telegram", "ntfy"]
    msg = sent[0][1]
    assert "Shop Preise" in msg and "1 geändert" in msg
    assert "Kaffeemaschine" in msg and "1.299" in msg and "1.249" in msg

    sent.clear()
    r3 = client.post(f"/api/jobs/{job['id']}/run").json()
    assert r3["diff"]["changed_count"] == 0 and sent == []

    assert client.patch(f"/api/jobs/{job['id']}", json={"notify": False}).json()["notify"] is False
    state["html"] = shop_html(
        prices={"Kaffeemaschine": "1.199,00 €", "Wasserkocher": "89,90 €", "Toaster": "12.50 €"}
    )
    r4 = client.post(f"/api/jobs/{job['id']}/run").json()
    assert r4["diff"]["changed_count"] == 1 and sent == []
    client.patch(f"/api/jobs/{job['id']}", json={"notify": True})

    async def failing(*args, **kwargs):
        raise browserless.BrowserlessError("Browserless weg")

    monkeypatch.setattr(browserless, "fetch_content", failing)
    r5 = client.post(f"/api/jobs/{job['id']}/run").json()
    assert r5["status"] == "error"
    assert len(sent) == 2
    assert "fehlgeschlagen" in sent[0][1] and "Browserless weg" in sent[0][1]

    # Versandfehler kippt den Lauf nicht; der andere Kanal wird weiter bedient
    sent.clear()

    async def tg_fail(*args, **kwargs):
        raise notify.NotifyError("Telegram down")

    monkeypatch.setattr(notify, "send_telegram", tg_fail)
    monkeypatch.setattr(browserless, "fetch_content", fake_fetch(state))
    state["html"] = shop_html(
        prices={"Kaffeemaschine": "1.149,00 €", "Wasserkocher": "89,90 €", "Toaster": "12.50 €"}
    )
    r6 = client.post(f"/api/jobs/{job['id']}/run").json()
    assert r6["status"] == "ok" and r6["diff"]["changed_count"] == 1
    assert [channel for channel, _ in sent] == ["ntfy"]


def test_empty_run_warnings_and_diagnostic_screenshot(client, monkeypatch):
    configure_settings(client)
    shot_calls: list[str] = []

    async def fake_shot(base_url, token, target_url, *, wait_ms=0, wait_selector="", full_page=False, timeout=None):
        shot_calls.append(target_url)
        return b"\x89PNG\r\n\x1a\nFAKE-SCREENSHOT"

    monkeypatch.setattr(browserless, "screenshot", fake_shot)
    state = {"html": SHOP_PAGE, "final_url": "https://shop.example/produkte", "http_status": 503}

    async def fake_fetch(base_url, token, target_url, *, wait_ms=0, wait_selector="", timeout=None):
        return dict(state)

    monkeypatch.setattr(browserless, "fetch_content", fake_fetch)
    plan = {**SHOP_PLAN, "item_selector": ".gibtsnicht"}
    job = create_job(client, plan=plan).json()

    run = client.post(f"/api/jobs/{job['id']}/run").json()
    assert run["status"] == "ok"
    assert run["item_count"] == 0
    assert run["has_screenshot"] is True
    assert run["screenshot"] == f"run-{run['id']}.png"
    assert any("0 Elemente" in w for w in run["warnings"])
    assert any("HTTP 503" in w for w in run["warnings"])
    assert shot_calls == ["https://shop.example/produkte"]
    path = config.SCREENSHOT_DIR / run["screenshot"]
    assert path.is_file() and path.read_bytes().startswith(b"\x89PNG")

    img = client.get(f"/api/runs/{run['id']}/screenshot")
    assert img.status_code == 200
    assert img.headers["content-type"] == "image/png"
    assert img.content.startswith(b"\x89PNG")
    assert client.get("/api/runs/99999/screenshot").status_code == 404

    job_detail = client.get(f"/api/jobs/{job['id']}").json()
    assert job_detail["last_run"]["has_screenshot"] is True
    runs = client.get(f"/api/jobs/{job['id']}/runs").json()
    assert runs[0]["has_screenshot"] is True and runs[0]["warnings"]

    # Erfolgreicher Lauf: kein Screenshot, keine Warnungen
    async def ok_fetch(base_url, token, target_url, *, wait_ms=0, wait_selector="", timeout=None):
        return {"html": SHOP_PAGE, "final_url": target_url, "http_status": 200}

    monkeypatch.setattr(browserless, "fetch_content", ok_fetch)
    job2 = create_job(client, name="OK", plan=SHOP_PLAN).json()
    shot_calls.clear()
    run2 = client.post(f"/api/jobs/{job2['id']}/run").json()
    assert run2["status"] == "ok" and run2["item_count"] == 3
    assert run2["has_screenshot"] is False and run2["screenshot"] is None
    assert run2["warnings"] == []
    assert shot_calls == []
    assert client.get(f"/api/runs/{run2['id']}/screenshot").status_code == 404


def test_quick_returns_all_items_preview_limits(client, monkeypatch):
    configure_settings(client)
    prices = {f"Produkt {i:02d}": f"{10 + i},00 €" for i in range(70)}
    html = shop_html(prices=prices)
    monkeypatch.setattr(browserless, "fetch_content", fake_fetch({"html": html}))
    fake_generate, _ = _mock_ai(dict(SHOP_PLAN))
    monkeypatch.setattr(ai_plan, "generate_plan", fake_generate)

    quick = client.post("/api/quick", json={"url": "https://shop.example", "goal": "Alle Preise"}).json()
    assert quick["item_count"] == 70 and len(quick["items"]) == 70
    preview = client.post("/api/preview", json={"url": "https://shop.example", "goal": "Alle Preise"}).json()
    assert preview["item_count"] == 70 and len(preview["items"]) == 60


def test_preview_retries_invalid_plan_and_stops_on_problem(client, monkeypatch):
    configure_settings(client)
    monkeypatch.setattr(browserless, "fetch_content", fake_fetch({"html": SHOP_PAGE}))
    calls: list[str] = []

    async def fake_generate(html, url, goal, *, api_key, model, feedback="", previous_plan=None, max_html_chars=None):
        calls.append(feedback)
        if len(calls) == 1:
            raise extract.PlanError("ungültiger CSS-Selektor 'div['")
        return {
            "plan": dict(SHOP_PLAN),
            "meta": {"model": model, "usage": {}, "html_chars": 10, "ai_summary": "ok"},
        }

    monkeypatch.setattr(ai_plan, "generate_plan", fake_generate)
    resp = client.post("/api/preview", json={"url": "https://shop.example", "goal": "Preise"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["attempts"] == 2 and data["item_count"] == 3
    assert "ungültig" in calls[1]

    calls2: list[int] = []

    async def problem_generate(*args, **kwargs):
        calls2.append(1)
        raise ai_plan.PlanProblem("Captcha erkannt")

    monkeypatch.setattr(ai_plan, "generate_plan", problem_generate)
    resp2 = client.post("/api/preview", json={"url": "https://shop.example", "goal": "Preise"})
    assert resp2.status_code == 422 and "Captcha" in resp2.json()["detail"]
    assert len(calls2) == 1


def test_job_notify_flag(client):
    j1 = create_job(client, name="Standard").json()
    assert j1["notify"] is True
    j2 = create_job(client, name="Stumm", notify=False).json()
    assert j2["notify"] is False
    patched = client.patch(f"/api/jobs/{j2['id']}", json={"notify": True}).json()
    assert patched["notify"] is True
    listed = {j["id"]: j for j in client.get("/api/jobs").json()}
    assert listed[j2["id"]]["notify"] is True and listed[j1["id"]]["notify"] is True


def test_db_migration_from_v1_schema(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, url TEXT NOT NULL,
            goal TEXT NOT NULL DEFAULT '', plan_json TEXT NOT NULL, cron TEXT NOT NULL DEFAULT '',
            enabled INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            last_run_id INTEGER
        );
        CREATE TABLE runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, job_id INTEGER NOT NULL, started_at TEXT NOT NULL,
            finished_at TEXT, status TEXT NOT NULL, trigger TEXT NOT NULL DEFAULT 'manual',
            error TEXT, duration_ms INTEGER, item_count INTEGER, data_json TEXT, diff_json TEXT,
            http_status INTEGER, final_url TEXT
        );
        INSERT INTO jobs(name, url, plan_json, created_at, updated_at)
        VALUES ('Alt', 'https://x', '{}', 't', 't');
        """
    )
    assert "notify" not in db._columns(conn, "jobs")
    db._migrate(conn)
    conn.commit()
    assert "notify" in db._columns(conn, "jobs")
    assert {"warnings_json", "screenshot"} <= db._columns(conn, "runs")
    assert conn.execute("SELECT notify FROM jobs WHERE name='Alt'").fetchone()[0] == 1
    db._migrate(conn)  # idempotent
    conn.close()

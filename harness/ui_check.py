#!/usr/bin/env python3
"""UI-, PWA- und Funktionsprüfung für ScrapeWacht (Playwright, Chromium).

Aufruf (Backend + Mock-Stack laufen bereits):
    python3 harness/ui_check.py --base http://127.0.0.1:8799 \\
        --browserless-url http://127.0.0.1:9911 --browserless-token testtoken \\
        --openrouter-key sk-mock-12345678 --openrouter-model mock/model-x \\
        --mock-control http://127.0.0.1:9911/_control \\
        [--shots /tmp/scrapewacht-ui-shots] [--save-previews]

Prüft:
  * Einstellungen speichern, Verbindungs-/Key-Test, Modellliste
  * Wizard: KI-Analyse, Vorschau, KI-Feedback, Plan-Test, Job speichern
  * Job-Detail: Lauf holen, zweiter Lauf mit Preisänderung (Diff), Export, Plan-Editor, KI-Neu-Erzeugung
  * Zweiter Job (News), Dashboard, Löschen mit Bestätigung
  * Mobile (320–430 px) und Desktop (768–1920 px): kein horizontales Scrollen,
    keine Überläufer, Inputs ≥ 16 px, Touch-Ziele ≥ 40 px, Fokus sichtbar
  * PWA: Manifest, Icons, Service Worker, Offline-Shell + klare Offline-Meldung
  * Screenshots inkl. docs/preview.png und docs/preview-mobile.png (mit --save-previews)
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
MOBILE_WIDTHS = [320, 360, 375, 390, 414, 430]
DESKTOP_WIDTHS = [768, 1024, 1280, 1440, 1920]

passed = 0
failed = 0
failures: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> bool:
    global passed, failed
    if condition:
        passed += 1
        print(f"PASS: {name}")
        return True
    failed += 1
    failures.append(name)
    print(f"FAIL: {name}" + (f" – {detail}" if detail else ""))
    return False


def http_json(url: str, method: str = "GET", payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_text(url: str) -> tuple[int, str]:
    with urllib.request.urlopen(url, timeout=30) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")


# ── E2E-Ablauf ───────────────────────────────────────────────────────────────

def run_e2e(page, args, shots: Path) -> dict:
    base = args.base
    ids: dict = {}

    # 1) Einstellungen
    page.goto(f"{base}/einstellungen", wait_until="networkidle")
    page.wait_for_selector("#set-b-url")
    check("Einstellungen: Setup-Banner nicht auf Einstellungsseite", page.locator(".setup-banner").count() == 0)

    page.fill("#set-b-url", args.browserless_url)
    page.fill("#set-b-token", args.browserless_token)
    page.fill("#set-o-model", "unsaved/model-keep")
    bcard = page.locator(".settings-card").nth(0)
    bcard.get_by_role("button", name="Speichern").click()
    page.get_by_text("Browserless-Einstellungen gespeichert.").wait_for(timeout=8000)
    check("Settings: Browserless-Speichern überschreibt ungespeichertes Modell nicht",
          page.input_value("#set-o-model") == "unsaved/model-keep", page.input_value("#set-o-model"))
    bcard.get_by_role("button", name="Verbindung testen").click()
    page.get_by_text("Verbindung erfolgreich").wait_for(timeout=10000)
    check("Browserless: Speichern + Verbindungstest", True)

    page.fill("#set-o-key", args.openrouter_key)
    page.fill("#set-o-model", args.openrouter_model)
    ocard = page.locator(".settings-card").nth(1)
    ocard.get_by_role("button", name="Speichern").click()
    page.get_by_text("OpenRouter-Einstellungen gespeichert.").wait_for(timeout=8000)
    ocard.get_by_role("button", name="Key testen").click()
    page.get_by_text("OpenRouter-Key gültig").wait_for(timeout=10000)
    ocard.get_by_role("button", name="Modelle laden").click()
    page.get_by_text("Modelle geladen").wait_for(timeout=10000)
    options = page.locator("#model-options option").count()
    check("OpenRouter: Speichern + Key-Test + Modellliste", options >= 3, f"Modelle: {options}")

    ncard = page.locator("section.settings-card", has_text="Benachrichtigungen")
    page.fill("#set-tg-token", "123456:MOCKTG-SECRET")
    page.fill("#set-tg-chat", "-100999")
    page.fill("#set-ntfy-url", args.notify_url)
    page.fill("#set-ntfy-topic", "scrapewacht-test")
    ncard.get_by_role("button", name="Speichern").click()
    page.get_by_text("Benachrichtigungs-Einstellungen gespeichert.").wait_for(timeout=8000)
    ncard.get_by_role("button", name="Testnachricht senden").click()
    page.get_by_text("Testnachricht:").wait_for(timeout=10000)
    notify_text = ncard.inner_text()
    check("Benachrichtigungen: Speichern + Testnachricht (Telegram + ntfy)",
          "✅ Telegram" in notify_text and "✅ ntfy" in notify_text, notify_text[:220])
    check("Einstellungen: Token/Keys maskiert (keine Klartext-Secrets)",
          "testtoken" not in page.content() and args.openrouter_key not in page.content()
          and "MOCKTG-SECRET" not in page.content())
    st0 = http_json(args.mock_state)
    ids["tg0"] = len(st0["telegram_messages"])
    ids["ntfy0"] = len(st0["ntfy_messages"])
    check("Benachrichtigungen: Testnachricht im Mock angekommen",
          ids["tg0"] >= 1 and ids["ntfy0"] >= 1 and "Testnachricht" in st0["telegram_messages"][-1]["text"])
    # Banner verschwindet nach Konfiguration
    page.goto(f"{base}/", wait_until="networkidle")
    page.wait_for_selector(".page-head h1")
    check("Setup-Banner nach Konfiguration weg", page.locator(".setup-banner").count() == 0)

    # 2) Wizard: Shop-Job
    page.goto(f"{base}/neu", wait_until="networkidle")
    page.fill("#new-url", "https://shop.example/produkte")
    page.fill("#new-goal", "Alle Produktnamen und Preise auf dieser Seite")
    page.get_by_role("button", name="Seite analysieren").click()
    page.get_by_role("heading", name="Extraktionsplan").wait_for(timeout=30000)
    heading_text = page.locator(".result-card").inner_text()
    check("Wizard: KI-Analyse liefert 8 Einträge", "8 Einträge" in heading_text, heading_text[:200])
    check("Wizard: Vorschau enthält Produkt + Preis", "Kaffeemaschine Barista Pro" in heading_text and "1.299" in heading_text)
    check("Wizard: Felder (titel, preis, link) angezeigt",
          all(name in heading_text for name in ("titel", "preis", "link")))

    # KI verbessern mit Feedback
    page.fill("#new-feedback", "Bitte nur Produkte mit Preis")
    page.get_by_role("button", name="KI verbessern").click()
    page.get_by_role("heading", name="Extraktionsplan").wait_for(timeout=30000)
    page.wait_for_function("() => !document.querySelector('#new-feedback')?.value")
    check("Wizard: KI verbessern mit Feedback", "8 Einträge" in page.locator(".result-card").inner_text())

    # Plan-Editor + Plan testen + bearbeitetes JSON übernehmen
    page.locator("details.plan-json summary").click()
    page.get_by_role("button", name="Plan testen").click()
    page.get_by_text("Plan funktioniert: 8 Einträge").wait_for(timeout=15000)
    check("Wizard: Plan testen funktioniert", True)
    edited_plan = json.loads(page.locator(".plan-json textarea").input_value())
    edited_plan["wait_ms"] = 777
    page.locator(".plan-json textarea").fill(json.dumps(edited_plan, ensure_ascii=False, indent=2))
    page.get_by_role("button", name="Weiter zu Zeitplan").click()
    page.wait_for_selector("#new-name", timeout=15000)
    check("Wizard: bearbeitetes Plan-JSON wird beim Weitergehen übernommen", page.locator("#new-name").is_visible())
    check("Wizard: Benachrichtigungs-Checkbox standardmäßig aktiv", page.locator("#new-notify").is_checked())

    page.fill("#new-name", "Beispiel-Shop Preise")
    page.select_option("#new-cron", "0 6 * * *")
    page.get_by_role("button", name="Scraper speichern").click()
    page.wait_for_url("**/job/*", timeout=15000)
    page.get_by_role("heading", name="Beispiel-Shop Preise").wait_for(timeout=10000)
    ids["shop_job"] = int(page.url.rstrip("/").split("/")[-1])
    check("Job: gespeichert und Detailseite geöffnet", ids["shop_job"] > 0)
    saved_job = http_json(f"{base}/api/jobs/{ids['shop_job']}")
    check("Wizard: bearbeiteter Plan (wait_ms=777) + notify=true gespeichert",
          saved_job["plan"]["wait_ms"] == 777 and saved_job["notify"] is True,
          f"wait_ms={saved_job['plan'].get('wait_ms')} notify={saved_job.get('notify')}")
    detail_text = page.locator(".detail-meta").inner_text()
    check("Job: Zeitplan Täglich 06:00 angezeigt", "Täglich um 06:00" in detail_text)

    # 3) Lauf 1
    page.get_by_role("button", name="Jetzt holen").first.click()
    page.locator(".run-title h2", has_text="Lauf #1").wait_for(timeout=30000)
    page.wait_for_selector(".data-table")
    table_text = page.locator(".run-card .data-table").inner_text()
    check("Lauf 1: 8 Einträge mit Produkt und Preis", "Kaffeemaschine Barista Pro" in table_text and "8 Einträge" in page.locator(".run-card").inner_text())
    st1 = http_json(args.mock_state)
    check("Benachrichtigungen: Erstlauf meldet nichts",
          len(st1["telegram_messages"]) == ids["tg0"] and len(st1["ntfy_messages"]) == ids["ntfy0"])

    # 4) Preis ändern, Lauf 2 → Diff
    http_json(args.mock_control, "POST", {"coffee_price": "1.249,00 €"})
    page.get_by_role("button", name="Jetzt holen").first.click()
    page.locator(".run-title h2", has_text="Lauf #2").wait_for(timeout=30000)
    page.wait_for_selector(".diff-panel")
    diff_text = page.locator(".diff-panel").inner_text()
    check("Lauf 2: Diff erkennt Preisänderung",
          "geändert (1)" in diff_text.lower() and "Kaffeemaschine Barista Pro" in diff_text,
          diff_text[:200])
    check("Lauf 2: Diff zeigt alt → neu", "1.299" in diff_text and "1.249" in diff_text)
    run_text = page.locator(".run-card").inner_text()
    check("Lauf 2: Tabelle zeigt neuen Preis", "1.249" in run_text)
    st2 = http_json(args.mock_state)
    tg_new = st2["telegram_messages"][ids["tg0"]:]
    ntfy_new = st2["ntfy_messages"][ids["ntfy0"]:]
    tg_text = tg_new[-1]["text"] if tg_new else ""
    check("Benachrichtigungen: Preisänderung löst Telegram + ntfy aus",
          len(tg_new) == 1 and len(ntfy_new) == 1
          and "geändert" in tg_text and "Kaffeemaschine Barista Pro" in tg_text and "1.249" in tg_text,
          tg_text[:200])
    check("Benachrichtigungen: Telegram-Chat-ID + ntfy-Topic korrekt",
          tg_new and tg_new[0]["chat_id"] == "-100999" and ntfy_new and ntfy_new[0]["topic"] == "scrapewacht-test")

    # 5) Export (API + Links in der UI)
    runs = http_json(f"{base}/api/jobs/{ids['shop_job']}/runs")
    ids["run2"] = runs[0]["id"]
    csv_status, csv_text = http_text(f"{base}/api/runs/{ids['run2']}/export?format=csv")
    check("Export CSV: enthält Daten", csv_status == 200 and "Kaffeemaschine Barista Pro" in csv_text and "1249.0" in csv_text)
    json_status, json_text = http_text(f"{base}/api/runs/{ids['run2']}/export?format=json")
    payload = json.loads(json_text)
    check("Export JSON: 8 Einträge", json_status == 200 and len(payload["items"]) == 8)
    export_links = page.locator(".export-actions a").count()
    check("Export-Buttons sichtbar", export_links == 2)

    # 6) Plan-Editor im Job
    plan_details = page.locator("details.collapsible", has_text="Extraktionsplan bearbeiten")
    plan_details.locator("summary").click()
    plan_details.get_by_role("button", name="Plan testen").click()
    plan_details.get_by_text("Plan funktioniert: 8 Einträge").wait_for(timeout=15000)
    plan_details.get_by_role("button", name="Plan speichern").click()
    plan_details.get_by_text("Plan gespeichert.").wait_for(timeout=15000)
    check("Job: Plan testen + speichern", True)

    # 7) KI-Plan neu erzeugen (verwerfen)
    ai_details = page.locator("details.collapsible", has_text="KI-Plan neu erzeugen")
    ai_details.locator("summary").click()
    ai_details.get_by_role("button", name="KI-Plan erzeugen").click()
    ai_details.get_by_text("Als Plan übernehmen").wait_for(timeout=30000)
    check("Job: KI-Plan-Vorschlag erscheint", "Vorschlag:" in ai_details.inner_text())
    ai_details.get_by_role("button", name="Verwerfen").click()
    check("Job: KI-Vorschlag verworfen", ai_details.get_by_text("Als Plan übernehmen").count() == 0)

    # Benachrichtigungen pro Job stummschalten/aktivieren
    page.get_by_role("button", name="Meldet").click()
    page.get_by_text("stummgeschaltet").wait_for(timeout=8000)
    check("Job: Benachrichtigungen stummgeschaltet", page.get_by_role("button", name="Stumm").count() == 1)
    page.get_by_role("button", name="Stumm").click()
    page.get_by_text("aktiviert.").wait_for(timeout=8000)
    check("Job: Benachrichtigungen wieder aktiviert", page.get_by_role("button", name="Meldet").count() == 1)

    # 8) Zweiter Job: News
    page.goto(f"{base}/neu", wait_until="networkidle")
    page.fill("#new-url", "https://news.example/energie")
    page.fill("#new-goal", "Alle Artikelüberschriften, Links und Datumsangaben")
    page.get_by_role("button", name="Seite analysieren").click()
    page.get_by_role("heading", name="Extraktionsplan").wait_for(timeout=30000)
    check("Wizard News: 5 Einträge", "5 Einträge" in page.locator(".result-card").inner_text())
    page.get_by_role("button", name="Weiter zu Zeitplan").click()
    page.fill("#new-name", "Energie-Nachrichten")
    page.select_option("#new-cron", "0 */6 * * *")
    page.get_by_role("button", name="Scraper speichern").click()
    page.wait_for_url("**/job/*", timeout=15000)
    page.get_by_role("heading", name="Energie-Nachrichten").wait_for(timeout=10000)
    ids["news_job"] = int(page.url.rstrip("/").split("/")[-1])
    page.get_by_role("button", name="Jetzt holen").first.click()
    page.locator(".run-title h2", has_text=re.compile(r"Lauf #\d+")).wait_for(timeout=30000)
    page.wait_for_selector(".run-card .data-table")
    check("News-Job: Lauf mit 5 Einträgen", "5 Einträge" in page.locator(".run-card").inner_text())
    st3 = http_json(args.mock_state)
    check("Benachrichtigungen: Erstlauf News meldet nichts",
          len(st3["telegram_messages"]) == ids["tg0"] + 1 and len(st3["ntfy_messages"]) == ids["ntfy0"] + 1)

    # 9) Dashboard
    page.goto(f"{base}/", wait_until="networkidle")
    page.wait_for_selector(".job-card")
    cards = page.locator(".job-card").count()
    check("Dashboard: 2 Job-Karten", cards == 2, f"Karten: {cards}")
    dash_text = page.locator(".content").inner_text()
    check("Dashboard: Statistiken (2 Scraper)", "Scraper" in dash_text and dash_text.count("Beispiel-Shop Preise") >= 1)
    check("Dashboard: Diff-Chips beim Shop-Job", "~1 geändert" in page.locator(".job-list").inner_text())

    # 10) Leer-Lauf: Warnung + Diagnose-Screenshot, danach Löschen mit Bestätigung
    empty_plan = {
        "item_selector": ".gibtsnicht",
        "fields": [{"name": "titel", "selector": "h1", "attr": "text", "type": "text"}],
        "key_field": "titel",
    }
    temp = http_json(
        f"{base}/api/jobs",
        "POST",
        {"name": "Wegwerf-Test", "url": "https://shop.example/leer", "goal": "Test", "plan": empty_plan, "cron": ""},
    )
    temp_run = http_json(f"{base}/api/jobs/{temp['id']}/run", "POST")
    check("Lauf ohne Einträge: Warnung + Diagnose-Screenshot",
          temp_run["status"] == "ok" and temp_run["item_count"] == 0
          and temp_run["has_screenshot"] is True
          and any("0 Elemente" in w for w in temp_run["warnings"])
          and str(temp_run.get("screenshot", "")).startswith("run-"),
          str(temp_run)[:200])
    page.reload(wait_until="networkidle")
    page.get_by_text("Wegwerf-Test").click()
    page.wait_for_url(f"**/job/{temp['id']}", timeout=15000)
    page.wait_for_selector(".run-card")
    check("UI: Warnungen bei leerem Lauf sichtbar", "0 Elemente" in page.locator(".run-warnings").inner_text())
    page.locator("details.screenshot-box summary").click()
    page.wait_for_function(
        "() => { const i = document.querySelector('.run-screenshot'); return !!(i && i.complete && i.naturalWidth > 0); }",
        timeout=10000,
    )
    width = page.evaluate("() => document.querySelector('.run-screenshot').naturalWidth")
    check("UI: Diagnose-Screenshot lädt", width > 0, f"naturalWidth={width}")
    page.get_by_role("button", name="Scraper löschen").click()
    page.get_by_role("dialog").wait_for(timeout=5000)
    page.get_by_role("button", name="Endgültig löschen").click()
    page.wait_for_url(f"{base}/", timeout=15000)
    page.wait_for_selector(".job-card")
    page.wait_for_timeout(300)
    check("Löschen: Job entfernt", page.locator(".job-card").count() == 2)

    return ids


# ── Layout-, PWA- und Offline-Prüfung ────────────────────────────────────────

OVERFLOW_JS = r"""
() => {
  const vw = window.innerWidth;
  const bad = [];
  const allowed = (el) => el.closest('.table-wrap, .code-block, pre, .runs-list, datalist, .modal-backdrop');
  for (const el of document.querySelectorAll('body *')) {
    const style = getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden') continue;
    const rect = el.getBoundingClientRect();
    if (rect.width === 0 && rect.height === 0) continue;
    if (rect.right > vw + 1 || rect.left < -1) {
      if (allowed(el)) continue;
      const cls = (el.className || '').toString().split(' ').slice(0, 2).join('.');
      bad.push(el.tagName.toLowerCase() + (cls ? '.' + cls : '') + ' [' + Math.round(rect.left) + '..' + Math.round(rect.right) + ']');
    }
  }
  return bad.slice(0, 6);
}
"""

SMALL_FONT_JS = r"""
() => {
  const bad = [];
  for (const el of document.querySelectorAll('input, select, textarea')) {
    const style = getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden') continue;
    const rect = el.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) continue;
    const size = parseFloat(style.fontSize);
    if (size < 16) bad.push((el.id || el.tagName.toLowerCase()) + ' ' + size + 'px');
  }
  return bad;
}
"""

TOUCH_JS = r"""
() => {
  const bad = [];
  const sel = 'button, .btn, .nav-link, .bottom-link, summary, input, select, .chip-btn, .run-item, .back-link, .brand';
  for (const el of document.querySelectorAll(sel)) {
    if (el.matches('input[type="checkbox"], input[type="radio"]')) continue; // Ziel ist die Label-Zeile (checkbox-row ≥ 44px)
    const style = getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden') continue;
    const rect = el.getBoundingClientRect();
    if (rect.width === 0 || rect.height === 0) continue;
    if (rect.height < 39.5) {
      const cls = (el.className || '').toString().split(' ').slice(0, 2).join('.');
      bad.push(el.tagName.toLowerCase() + (cls ? '.' + cls : '') + ' ' + Math.round(rect.height) + 'px');
    }
  }
  return bad.slice(0, 8);
}
"""


def check_layout(browser, base: str, routes: list[str], shots: Path) -> None:
    viewports = [(w, True) for w in MOBILE_WIDTHS] + [(w, False) for w in DESKTOP_WIDTHS]
    for width, mobile in viewports:
        ctx = browser.new_context(
            viewport={"width": width, "height": 844 if mobile else 900},
            is_mobile=mobile,
            has_touch=mobile,
            device_scale_factor=3 if mobile else 1,
        )
        page = ctx.new_page()
        console_errors: list[str] = []
        bad_responses: list[str] = []
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: console_errors.append(str(err)))
        page.on("response", lambda resp: bad_responses.append(f"{resp.status} {resp.url}") if resp.status >= 400 else None)

        for route in routes:
            page.goto(base + route, wait_until="networkidle")
            page.wait_for_selector(".page-head h1", timeout=15000)
            page.wait_for_timeout(150)
            overflow = page.evaluate(OVERFLOW_JS)
            scroll = page.evaluate(
                "() => ({ doc: document.documentElement.scrollWidth, body: document.body.scrollWidth, vw: window.innerWidth, x: (window.scrollTo(200, 0), window.scrollX) })"
            )
            label = f"{width}px {route}"
            check(f"Layout {label}: kein horizontales Scrollen",
                  scroll["doc"] <= scroll["vw"] and scroll["body"] <= scroll["vw"] and scroll["x"] == 0,
                  f"doc={scroll['doc']} body={scroll['body']} vw={scroll['vw']} scrollX={scroll['x']}")
            check(f"Layout {label}: keine Überläufer", len(overflow) == 0, "; ".join(overflow))
            if mobile:
                fonts = page.evaluate(SMALL_FONT_JS)
                check(f"Layout {label}: Inputs ≥ 16px", len(fonts) == 0, "; ".join(fonts))
                touch = page.evaluate(TOUCH_JS)
                check(f"Layout {label}: Touch-Ziele ≥ 40px", len(touch) == 0, "; ".join(touch))
                clip = page.evaluate(
                    "() => { const s = getComputedStyle(document.documentElement); const l = document.getElementById('root'); return { ox: s.overflowX, ob: s.overscrollBehaviorX, scrollable: document.documentElement.scrollWidth > window.innerWidth }; }"
                )
                check(f"Layout {label}: overflow-x clip", clip["ox"] == "clip" and clip["ob"] == "none", str(clip))
            if width in (390, 1440):
                page.screenshot(path=str(shots / f"route{route.replace('/', '_') or '_root'}_{width}.png"), full_page=False)

        check(f"Layout {width}px: keine JS-Fehler", len(console_errors) == 0, "; ".join(console_errors[:3]))
        check(f"Layout {width}px: keine 4xx/5xx-Antworten", len(bad_responses) == 0, "; ".join(bad_responses[:3]))
        ctx.close()


def check_focus(browser, base: str) -> None:
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base + "/", wait_until="networkidle")
    page.wait_for_selector(".job-card")
    seen = False
    for _ in range(8):
        page.keyboard.press("Tab")
        info = page.evaluate(
            "() => { const el = document.activeElement; if (!el) return null; const s = getComputedStyle(el); return { fv: el.matches(':focus-visible'), outline: s.outlineStyle, width: s.outlineWidth }; }"
        )
        if info and info["fv"] and info["outline"] != "none":
            seen = True
            break
    check("Desktop: :focus-visible per Tab sichtbar", seen)
    ctx.close()


def check_pwa(browser, base: str) -> None:
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=3)
    page = ctx.new_page()
    page.goto(base + "/", wait_until="networkidle")
    page.wait_for_selector(".page-head h1")

    manifest_link = page.locator('link[rel="manifest"]').get_attribute("href")
    check("PWA: Manifest verlinkt", bool(manifest_link))
    status, body = http_text(base + (manifest_link or "/manifest.webmanifest"))
    manifest = json.loads(body) if status == 200 else {}
    ok_fields = all(k in manifest for k in ("name", "short_name", "start_url", "display", "theme_color", "background_color", "icons"))
    check("PWA: Manifest-Felder vollständig", status == 200 and ok_fields and manifest.get("display") == "standalone")
    sizes = {i.get("sizes") for i in manifest.get("icons", [])}
    purposes = {i.get("purpose") for i in manifest.get("icons", [])}
    check("PWA: Icons 192/512 + maskable", {"192x192", "512x512"} <= sizes and "maskable" in purposes, str(sizes))

    icon_ok = page.evaluate(
        """async (srcs) => {
          const out = [];
          for (const { src, size } of srcs) {
            const img = new Image();
            const ok = await new Promise((resolve) => {
              img.onload = () => resolve(img.naturalWidth === size && img.naturalHeight === size);
              img.onerror = () => resolve(false);
              img.src = src;
            });
            out.push({ src, ok });
          }
          return out;
        }""",
        [{"src": "/icons/icon-192.png", "size": 192}, {"src": "/icons/icon-512.png", "size": 512},
         {"src": "/icons/icon-maskable-512.png", "size": 512}, {"src": "/icons/apple-touch-icon-180.png", "size": 180}],
    )
    check("PWA: Icon-URLs laden mit korrekter Größe", all(i["ok"] for i in icon_ok), str(icon_ok))
    apple = page.locator('link[rel="apple-touch-icon"]').get_attribute("href") or ""
    check("PWA: apple-touch-icon 180 verlinkt", "180" in apple)
    viewport = page.locator('meta[name="viewport"]').get_attribute("content") or ""
    check("PWA: viewport-fit=cover", "viewport-fit=cover" in viewport)
    metas = page.evaluate(
        "() => ({ theme: !!document.querySelector('meta[name=\"theme-color\"]'), capable: !!document.querySelector('meta[name=\"apple-mobile-web-app-capable\"]'), title: !!document.querySelector('meta[name=\"apple-mobile-web-app-title\"]') })"
    )
    check("PWA: theme-color + Apple-Metas", all(metas.values()), str(metas))

    sw_status, sw_text = http_text(base + "/sw.js")
    check("PWA: Service Worker erreichbar", sw_status == 200 and "fetch" in sw_text)

    sw_ready = page.evaluate(
        """async () => {
          if (!('serviceWorker' in navigator)) return { ok: false, reason: 'kein serviceWorker' };
          try {
            const reg = await Promise.race([
              navigator.serviceWorker.ready,
              new Promise((_, rej) => setTimeout(() => rej(new Error('timeout')), 8000)),
            ]);
            return { ok: !!reg.active, scope: reg.scope };
          } catch (e) { return { ok: false, reason: String(e) }; }
        }"""
    )
    check("PWA: Service Worker aktiv (Secure Context)", sw_ready.get("ok") is True, str(sw_ready))

    # Offline: Shell lädt, API-Fehler wird klar angezeigt (kein weißer Bildschirm)
    if sw_ready.get("ok"):
        page.wait_for_timeout(400)
        ctx.set_offline(True)
        try:
            page.reload(wait_until="domcontentloaded", timeout=15000)
            page.wait_for_timeout(500)
            title = page.title()
            body_text = page.locator("body").inner_text(timeout=5000)
            check("Offline: App-Shell geladen (Titel + Inhalt)", "ScrapeWacht" in title and len(body_text.strip()) > 20, body_text[:120])
            page.get_by_text("Keine Verbindung zum Server").first.wait_for(timeout=8000)
            check("Offline: klare Fehlermeldung statt weißer Seite", True)
        except Exception as exc:  # noqa: BLE001
            check("Offline: Shell + Meldung", False, str(exc)[:200])
        finally:
            ctx.set_offline(False)
            try:
                page.reload(wait_until="networkidle", timeout=15000)
            except Exception:  # noqa: BLE001
                pass
    ctx.close()


def take_previews(browser, base: str, shots: Path, docs_dir: Path | None) -> None:
    # Desktop 1440x900
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    page = ctx.new_page()
    page.goto(base + "/", wait_until="networkidle")
    page.wait_for_selector(".job-card")
    page.wait_for_timeout(500)
    dash = shots / "preview-dashboard-1440.png"
    page.screenshot(path=str(dash), full_page=False)
    if docs_dir:
        docs_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(dash, docs_dir / "preview.png")

    # Job-Detail (Shop mit Diff)
    page.locator(".job-card", has_text="Beispiel-Shop Preise").get_by_role("link", name="Details").click()
    page.wait_for_selector(".run-card .data-table")
    page.wait_for_timeout(400)
    job_shot = shots / "preview-job-1440.png"
    page.screenshot(path=str(job_shot), full_page=False)
    if docs_dir:
        shutil.copyfile(job_shot, docs_dir / "preview-job.png")

    # Wizard-Vorschau (falls vorhanden) – Einstellungen nicht screenshotten (Masken ok, aber unnötig)
    ctx.close()

    # Mobil 390x844
    ctx = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=3)
    page = ctx.new_page()
    page.goto(base + "/", wait_until="networkidle")
    page.wait_for_selector(".job-card")
    page.wait_for_timeout(500)
    mobile = shots / "preview-dashboard-390.png"
    page.screenshot(path=str(mobile), full_page=False)
    if docs_dir:
        shutil.copyfile(mobile, docs_dir / "preview-mobile.png")
    ctx.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="ScrapeWacht UI-Check")
    parser.add_argument("--base", default="http://127.0.0.1:8799")
    parser.add_argument("--browserless-url", default="http://127.0.0.1:9911")
    parser.add_argument("--browserless-token", default="testtoken")
    parser.add_argument("--openrouter-key", default="sk-mock-12345678")
    parser.add_argument("--openrouter-model", default="mock/model-x")
    parser.add_argument("--mock-control", default="http://127.0.0.1:9911/_control")
    parser.add_argument("--mock-state", default="http://127.0.0.1:9911/_state")
    parser.add_argument("--notify-url", default="http://127.0.0.1:9911/ntfy")
    parser.add_argument("--shots", default="/tmp/scrapewacht-ui-shots")
    parser.add_argument("--save-previews", action="store_true")
    parser.add_argument("--skip-layout", action="store_true")
    args = parser.parse_args()
    args.base = args.base.rstrip("/")

    shots = Path(args.shots)
    shots.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        ids: dict = {}
        try:
            ids = run_e2e(page, args, shots)
        except Exception as exc:  # noqa: BLE001
            check("E2E-Ablauf vollständig", False, f"{type(exc).__name__}: {exc}"[:400])
            page.screenshot(path=str(shots / "e2e-fehler.png"), full_page=False)
        ctx.close()

        if ids.get("shop_job"):
            if not args.skip_layout:
                routes = ["/", "/neu", f"/job/{ids['shop_job']}", "/einstellungen"]
                check_layout(browser, args.base, routes, shots)
                check_focus(browser, args.base)
            check_pwa(browser, args.base)
            if failed == 0:
                take_previews(browser, args.base, shots, ROOT / "docs" if args.save_previews else None)
        browser.close()

    print(f"\nERGEBNIS: {passed} bestanden, {failed} fehlgeschlagen")
    if failures:
        print("Fehlgeschlagen:")
        for name in failures:
            print("  -", name)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

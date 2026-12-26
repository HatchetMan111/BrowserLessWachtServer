"""KI-Planerstellung: HTML bereinigen, OpenRouter fragen, Plan validieren."""
from __future__ import annotations

import json
import re

import extract
import openrouter


class PlanProblem(extract.PlanError):
    """Die KI meldet ein inhaltliches Problem der Seite (Captcha, leer, Consent)."""


PLAN_SYSTEM_PROMPT = """Du bist ein präziser Web-Scraping-Assistent. Aus einer gerenderten Webseite und einem Ziel in Klartext erstellst du einen Extraktionsplan mit CSS-Selektoren.

Antworte AUSSCHLIESSLICH mit gültigem JSON, ohne Markdown, ohne Erklärungen, genau nach diesem Schema:
{
  "summary": "kurze deutsche Beschreibung, was extrahiert wird",
  "item_selector": "CSS-Selektor für ein wiederkehrendes Element (z.B. 'article.product'); leerer String bei einem einzelnen Datensatz",
  "fields": [
    {"name": "feldname", "selector": "CSS-Selektor relativ zum Item", "attr": "text", "type": "text"}
  ],
  "key_field": "Name des Feldes, das einen Eintrag eindeutig identifiziert (z.B. titel oder link)",
  "wait_ms": 1500,
  "wait_selector": ""
}

Regeln:
- Nur CSS-Selektoren, die in querySelectorAll / BeautifulSoup funktionieren: kein XPath, kein :contains, kein Playwright-Text wie 'text=...'.
- item_selector trifft die sich wiederholenden Einträge. Die fields-Selektoren werden INNERHALB jedes Eintrags gesucht (relativ zum Item).
- Bei einem einzelnen Datensatz (z.B. eine einzelne Produktseite): item_selector leer lassen, fields beziehen sich auf die ganze Seite.
- attr: "text" (Standard, sichtbarer Text), "html", oder ein HTML-Attribut wie "href", "src", "data-...".
- type: "text" (Standard), "price" für Preise (nur der Preis-Text, z.B. "1.299,00 €" oder "89,90 €"), "number" für Zahlen, "url" für Links (dann attr "href"), "html" für rohes HTML.
- name: kleingeschrieben, ohne Umlaute/Leerzeichen, z.B. titel, preis, link, bewertung, datum.
- key_field: das Feld, das jeden Eintrag eindeutig identifiziert (bevorzugt Titel/Name oder Link).
- max. 12 Felder; nimm nur Felder, die das Ziel verlangt und die auf der Seite tatsächlich vorkommen. Fehlende Felder weglassen.
- wait_ms: 0 bis 8000 (nur setzen, wenn die Seite Daten sichtbar nachlädt); wait_selector: optional ein CSS-Selektor auf ein Datenelement, falls die Seite langsam lädt.
- Wenn die Seite keine passenden Daten zeigt (Consent-Banner, Captcha, Fehlermeldung, leer): setze "problem": "kurze deutsche Erklärung" und "fields": [].
- Wenn Daten in wiederholten Karten/Zeilen stecken, wähle den kleinsten Container, der genau einen Eintrag umfasst.
- Prüfe die Selektoren sorgfältig gegen das gezeigte HTML: Klassen, IDs und Struktur müssen exakt so existieren."""


def build_user_prompt(
    html: str,
    url: str,
    goal: str,
    *,
    feedback: str = "",
    previous_plan: dict | None = None,
) -> str:
    parts = [
        f"URL: {url}",
        f"Ziel: {goal.strip()}",
        "",
        "Bereinigtes, gerendertes HTML der Seite (ggf. gekürzt):",
        "```html",
        html,
        "```",
    ]
    if feedback.strip():
        parts += ["", f"Zusätzliches Feedback / Korrekturhinweis: {feedback.strip()}"]
    if previous_plan:
        parts += [
            "",
            "Der vorherige Plan (bitte korrigieren/verbessern):",
            "```json",
            json.dumps(previous_plan, ensure_ascii=False)[:4000],
            "```",
        ]
    return "\n".join(parts)


def parse_json_content(content: str) -> dict:
    """Robust JSON aus der Modellantwort holen (Code-Fences, Vor-/Nachtext)."""
    text = (content or "").strip()
    if not text:
        raise extract.PlanError("Die KI hat eine leere Antwort geliefert.")
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, flags=re.S | re.I)
    if fence:
        text = fence.group(1).strip()
    try:
        data = json.loads(text)
    except ValueError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise extract.PlanError("Die KI-Antwort enthält kein JSON-Objekt.")
        snippet = text[start : end + 1]
        try:
            data = json.loads(snippet)
        except ValueError as exc:
            raise extract.PlanError(f"Die KI-Antwort ist kein gültiges JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise extract.PlanError("Die KI-Antwort ist kein JSON-Objekt.")
    return data


def normalize_ai_plan(raw: dict) -> dict:
    """KI-Rohplan prüfen und in einen gültigen Plan verwandeln."""
    if raw.get("problem"):
        raise PlanProblem(str(raw["problem"]).strip()[:500])
    if not raw.get("fields"):
        raise extract.PlanError("Die KI hat keine extrahierbaren Felder gefunden.")
    # Explizit None-Werte nicht als Selektor interpretieren.
    cleaned = {
        "summary": raw.get("summary") or "",
        "item_selector": raw.get("item_selector") or "",
        "fields": raw.get("fields") or [],
        "key_field": raw.get("key_field") or "",
        "wait_ms": raw.get("wait_ms") or 0,
        "wait_selector": raw.get("wait_selector") or "",
        "max_items": raw.get("max_items") or 200,
    }
    return extract.validate_plan(cleaned)


async def generate_plan(
    html: str,
    url: str,
    goal: str,
    *,
    api_key: str,
    model: str,
    feedback: str = "",
    previous_plan: dict | None = None,
    max_html_chars: int | None = None,
) -> dict:
    """HTML bereinigen, KI nach Plan fragen, Plan validieren."""
    pruned = extract.prune_html(html, max_html_chars)
    user_prompt = build_user_prompt(
        pruned, url, goal, feedback=feedback, previous_plan=previous_plan
    )
    result = await openrouter.chat(
        api_key,
        model,
        [
            {"role": "system", "content": PLAN_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
    )
    raw = parse_json_content(result["content"])
    plan = normalize_ai_plan(raw)
    return {
        "plan": plan,
        "meta": {
            "model": result.get("model") or model,
            "usage": result.get("usage") or {},
            "html_chars": len(pruned),
            "ai_summary": str(raw.get("summary") or "").strip()[:300],
        },
    }

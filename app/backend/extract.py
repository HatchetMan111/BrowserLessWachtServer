"""Extraktion: Plan-Validierung, HTML-Auswertung mit CSS-Selektoren, Preis-Parser, Diff."""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from soupsieve import compile as css_compile

import config


class PlanError(Exception):
    """Ungültiger oder unanwendbarer Extraktionsplan."""


# ── Zahlen- und Preis-Parser ─────────────────────────────────────────────────

_NUM_RE = re.compile(r"-?\d[\d.,\s'’]*")


def parse_price(text: object) -> float | None:
    """Preis aus einem Text wie '1.299,00 €', '€ 12.99', '89,- €' lesen."""
    if text is None:
        return None
    raw = str(text)
    raw = raw.replace("\u00a0", " ").replace("\u202f", " ")
    match = _NUM_RE.search(raw)
    if not match:
        return None
    token = match.group(0).strip()
    token = token.replace(" ", "").replace("'", "").replace("’", "")
    token = token.rstrip(".,")
    if not token or token in ("-",):
        return None

    has_dot = "." in token
    has_comma = "," in token
    if has_dot and has_comma:
        if token.rfind(",") > token.rfind("."):
            # 1.299,00 (deutsch)
            token = token.replace(".", "").replace(",", ".")
        else:
            # 1,299.00 (englisch)
            token = token.replace(",", "")
    elif has_comma:
        parts = token.split(",")
        if len(parts) > 2:
            # 1,299,000 -> Tausender
            token = token.replace(",", "")
        elif len(parts) == 2 and 0 < len(parts[1]) <= 2:
            token = token.replace(",", ".")
        else:
            token = token.replace(",", "")
    elif has_dot:
        parts = token.split(".")
        if len(parts) > 2:
            token = token.replace(".", "")
        elif len(parts) == 2:
            decimals = len(parts[1])
            if decimals == 3 and parts[0] not in ("0", ""):
                # 1.299 € -> Tausenderpunkt
                token = token.replace(".", "")
            elif decimals <= 2:
                pass  # z.B. 12.99
            else:
                token = token.replace(".", "")

    try:
        return float(token)
    except ValueError:
        return None


def parse_number(text: object) -> float | None:
    if text is None:
        return None
    raw = str(text).replace("\u00a0", " ").strip()
    match = _NUM_RE.search(raw)
    if not match:
        return None
    token = match.group(0).strip().replace(" ", "").replace("'", "").replace("’", "")
    token = token.rstrip(".,")
    has_dot = "." in token
    has_comma = "," in token
    if has_dot and has_comma:
        if token.rfind(",") > token.rfind("."):
            token = token.replace(".", "").replace(",", ".")
        else:
            token = token.replace(",", "")
    elif has_comma:
        parts = token.split(",")
        if len(parts) == 2 and 0 < len(parts[1]) <= 2:
            token = token.replace(",", ".")
        else:
            token = token.replace(",", "")
    elif has_dot:
        parts = token.split(".")
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3):
            token = token.replace(".", "")
    try:
        return float(token)
    except ValueError:
        return None


# ── Plan-Validierung ─────────────────────────────────────────────────────────

def slugify_field(name: str, index: int = 0) -> str:
    value = (name or "").strip().lower()
    for src, dst in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        value = value.replace(src, dst)
    value = re.sub(r"[^a-z0-9]+", "_", value).strip("_")
    if not value:
        value = f"feld_{index + 1}"
    if value[0].isdigit():
        value = f"f_{value}"
    return value[:40]


def _validate_selector(selector: str, label: str, *, allow_empty: bool = False) -> str:
    selector = (selector or "").strip()
    if not selector:
        if allow_empty:
            return ""
        raise PlanError(f"{label}: Selektor fehlt.")
    if selector in ("self", ":scope", "."):
        return selector
    try:
        css_compile(selector)
    except Exception as exc:  # soupsieve.SelectorSyntaxError u.a.
        raise PlanError(f"{label}: ungültiger CSS-Selektor '{selector}' ({exc})") from exc
    return selector


def validate_plan(raw: dict) -> dict:
    """Plan aus UI/API strict normalisieren; wirft PlanError bei Problemen."""
    if not isinstance(raw, dict):
        raise PlanError("Plan muss ein JSON-Objekt sein.")
    fields_raw = raw.get("fields")
    if not isinstance(fields_raw, list) or not fields_raw:
        raise PlanError("Plan enthält keine Felder (fields).")

    fields: list[dict] = []
    seen: set[str] = set()
    for index, item in enumerate(fields_raw[:12]):
        if not isinstance(item, dict):
            raise PlanError(f"Feld {index + 1} ist kein Objekt.")
        name = slugify_field(str(item.get("name") or ""), index)
        base = name
        suffix = 2
        while name in seen:
            name = f"{base}_{suffix}"
            suffix += 1
        selector = _validate_selector(str(item.get("selector") or ""), f"Feld '{name}'")
        attr = str(item.get("attr") or "text").strip().lower() or "text"
        if attr not in ("text", "html") and not re.fullmatch(r"[a-zA-Z_:][-a-zA-Z0-9_:.]*", attr):
            raise PlanError(f"Feld '{name}': ungültiges Attribut '{attr}'.")
        ftype = str(item.get("type") or "text").strip().lower()
        if ftype not in ("text", "price", "number", "url", "html"):
            ftype = "text"
        fields.append({"name": name, "selector": selector, "attr": attr, "type": ftype})
        seen.add(name)

    names = [f["name"] for f in fields]
    key_field = str(raw.get("key_field") or "").strip()
    if key_field not in names:
        key_field = names[0]

    item_selector = _validate_selector(str(raw.get("item_selector") or ""), "item_selector", allow_empty=True)
    wait_ms_raw = raw.get("wait_ms") or 0
    try:
        wait_ms = int(wait_ms_raw)
    except (TypeError, ValueError):
        wait_ms = 0
    wait_ms = max(0, min(wait_ms, 15000))
    wait_selector = _validate_selector(str(raw.get("wait_selector") or ""), "wait_selector", allow_empty=True)

    max_items_raw = raw.get("max_items") or config.MAX_ITEMS_DEFAULT
    try:
        max_items = int(max_items_raw)
    except (TypeError, ValueError):
        max_items = config.MAX_ITEMS_DEFAULT
    max_items = max(1, min(max_items, config.MAX_ITEMS_HARD_LIMIT))

    return {
        "summary": str(raw.get("summary") or "").strip()[:300],
        "item_selector": item_selector,
        "fields": fields,
        "key_field": key_field,
        "wait_ms": wait_ms,
        "wait_selector": wait_selector,
        "max_items": max_items,
    }


# ── HTML-Bereinigung für die KI ──────────────────────────────────────────────

_KEEP_ATTRS = {
    "class", "id", "href", "src", "alt", "title", "itemprop", "itemtype", "name",
    "content", "value", "role", "aria-label", "datetime", "type",
}
_DROP_TAGS = ("script", "style", "noscript", "svg", "canvas", "template", "iframe", "link", "meta")


def _strip_unused_attrs(soup: BeautifulSoup) -> None:
    for tag in soup.find_all(True):
        for attr in list(tag.attrs.keys()):
            key = attr if isinstance(attr, str) else str(attr)
            lower = key.lower()
            keep = lower in _KEEP_ATTRS or lower.startswith("data-")
            if not keep:
                del tag.attrs[attr]
                continue
            value = tag.attrs[attr]
            if isinstance(value, list):
                value = " ".join(str(v) for v in value)
            text = str(value)
            if len(text) > 400 or text.startswith("data:"):
                del tag.attrs[attr]
            else:
                tag.attrs[attr] = text


def _trim_repeated_children(soup: BeautifulSoup, keep: int = 6) -> bool:
    changed = False
    for parent in soup.find_all(True):
        groups: dict[str, list] = {}
        for child in list(parent.find_all(True, recursive=False)):
            groups.setdefault(child.name, []).append(child)
        for name, kids in groups.items():
            if len(kids) > keep:
                for kid in kids[keep:]:
                    kid.decompose()
                    changed = True
    return changed


def prune_html(html: str, max_chars: int | None = None) -> str:
    """HTML auf das Wesentliche reduzieren, damit es in den LLM-Kontext passt."""
    if not html:
        return ""
    limit = max_chars or config.MAX_HTML_FOR_AI
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(_DROP_TAGS):
        tag.decompose()
    for comment in soup.find_all(string=lambda s: s.__class__.__name__ == "Comment"):
        comment.extract()
    _strip_unused_attrs(soup)
    root = soup.body or soup
    _trim_repeated_children(soup, keep=6)
    compact = re.sub(r"\s+", " ", str(root)).strip()

    rounds = 0
    while len(compact) > limit and rounds < 4:
        rounds += 1
        if not _trim_repeated_children(soup, keep=max(2, 6 - rounds)):
            break
        compact = re.sub(r"\s+", " ", str(root)).strip()

    if len(compact) > limit:
        compact = compact[:limit] + "<!-- HTML gekürzt -->"
    return compact


# ── Extraktion ───────────────────────────────────────────────────────────────

def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def extract_items(html: str, plan: dict, *, base_url: str = "") -> dict:
    """Plan auf gerendertes HTML anwenden. Gibt items + Warnungen zurück."""
    plan = validate_plan(plan)
    soup = BeautifulSoup(html or "", "html.parser")
    item_selector = plan["item_selector"]
    try:
        elements = soup.select(item_selector) if item_selector else [soup]
    except Exception as exc:
        raise PlanError(f"item_selector '{item_selector}' konnte nicht ausgewertet werden: {exc}") from exc

    warnings: list[str] = []
    if item_selector and not elements:
        warnings.append(f"item_selector '{item_selector}' hat 0 Elemente gefunden.")

    rows: list[dict] = []
    max_items = plan.get("max_items") or config.MAX_ITEMS_DEFAULT
    for element in elements[:max_items]:
        row: dict = {}
        for field in plan["fields"]:
            selector = field["selector"]
            attr = field["attr"]
            ftype = field["type"]
            try:
                node = element if selector in ("", "self", ":scope", ".") else element.select_one(selector)
            except Exception as exc:
                raise PlanError(f"Feld '{field['name']}': Selektor '{selector}' fehlgeschlagen ({exc})") from exc
            raw = None
            if node is not None:
                if attr in ("text", ""):
                    raw = node.get_text(" ", strip=True)
                elif attr == "html":
                    raw = str(node)
                else:
                    raw = node.get(attr)
                    if isinstance(raw, list):
                        raw = " ".join(str(v) for v in raw)
                    if isinstance(raw, str) and attr in ("href", "src") and base_url:
                        raw = urljoin(base_url, raw.strip())
            if raw is None:
                value = None
            elif not isinstance(raw, str):
                value = str(raw)
            else:
                raw = raw.strip()
                if not raw:
                    value = None
                elif ftype == "price":
                    parsed = parse_price(raw)
                    value = parsed if parsed is not None else _clean_text(raw)
                elif ftype == "number":
                    parsed = parse_number(raw)
                    value = parsed if parsed is not None else _clean_text(raw)
                elif ftype == "html":
                    value = raw
                else:
                    value = _clean_text(raw)
            row[field["name"]] = value
        if any(v not in (None, "") for v in row.values()):
            rows.append(row)

    if len(elements) > max_items:
        warnings.append(f"Auf {max_items} von {len(elements)} gefundenen Elementen begrenzt.")
    if not rows:
        warnings.append("Keine Einträge extrahiert – Plan oder Seite prüfen.")
    return {"items": rows, "warnings": warnings, "total_found": len(elements)}


# ── Vergleich zweier Läufe ───────────────────────────────────────────────────

def _norm_value(value: object) -> str:
    if isinstance(value, float):
        return f"{value:.4f}"
    if value is None:
        return ""
    return str(value).strip()


def _index_rows(rows: list[dict], key_field: str) -> dict[str, dict]:
    counts: dict[str, int] = {}
    indexed: dict[str, dict] = {}
    for row in rows:
        base = _norm_value(row.get(key_field))
        counts[base] = counts.get(base, 0) + 1
        key = base if counts[base] == 1 else f"{base} #{counts[base]}"
        indexed[key] = row
    return indexed


def diff_items(old_rows: list[dict] | None, new_rows: list[dict], key_field: str) -> dict:
    """Vergleicht zwei Läufe anhand key_field (Fallback: Position)."""
    if old_rows is None:
        return {
            "first_run": True,
            "added_count": len(new_rows),
            "removed_count": 0,
            "changed_count": 0,
            "same_count": 0,
            "added": new_rows[:100],
            "removed": [],
            "changed": [],
        }

    old_index = _index_rows(old_rows, key_field)
    new_index = _index_rows(new_rows, key_field)

    added: list[dict] = []
    removed: list[dict] = []
    changed: list[dict] = []

    for key, row in new_index.items():
        if key not in old_index:
            added.append(row)
            continue
        old_row = old_index[key]
        changes: dict[str, dict] = {}
        for field in list(dict.fromkeys([*old_row.keys(), *row.keys()])):
            old_value, new_value = old_row.get(field), row.get(field)
            if _norm_value(old_value) != _norm_value(new_value):
                changes[field] = {"old": old_value, "new": new_value}
        if changes:
            changed.append({"key": key, "fields": changes})

    for key, row in old_index.items():
        if key not in new_index:
            removed.append(row)

    same = sum(1 for key in new_index if key in old_index) - len(changed)
    return {
        "first_run": False,
        "added_count": len(added),
        "removed_count": len(removed),
        "changed_count": len(changed),
        "same_count": max(0, same),
        "added": added[:100],
        "removed": removed[:100],
        "changed": changed[:100],
    }

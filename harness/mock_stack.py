#!/usr/bin/env python3
"""Mock-Stack für ScrapeWacht: Browserless- und OpenRouter-Mock auf einem Port.

Aufruf:
    python3 harness/mock_stack.py --port 9911 --token testtoken

Routen:
  POST /content?token=...          Browserless-Mock (HTML-Modus, Shop- und News-Seiten)
  POST /v1/chat/completions        OpenRouter-Mock (liefert Extraktionspläne)
  GET  /v1/key                     Key-Test
  GET  /v1/models                  Modellliste
  POST /screenshot?token=...       Browserless-Screenshot-Mock (liefert ein kleines PNG)
  POST /bot<token>/sendMessage     Telegram-Mock (sammelt Nachrichten in STATE)
  POST /ntfy/<topic>               ntfy-Mock (sammelt Nachrichten in STATE)
  POST /_control                   Zustand ändern, z. B. {"coffee_price": "1.249,00 €"}
  GET  /_state                     Zähler + gesammelte Telegram-/ntfy-Nachrichten
  GET  /_health                    {"status":"ok"}
"""
from __future__ import annotations

import argparse
import base64
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

STATE: dict = {
    "token": "testtoken",
    "coffee_price": "1.299,00 €",
    "content_calls": 0,
    "chat_calls": 0,
    "screenshot_calls": 0,
    "telegram_messages": [],
    "ntfy_messages": [],
}

# Kleines gültiges PNG (64x40) als Screenshot-Mock
TINY_PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAEAAAAAoCAIAAADBrGu+AAAArklEQVR4nO2ZMQ5AQBREERUSp3AJt1HqHEWndBuXcA69YhPZhCWCnR2ZV5Eo/svs+AlxVpQRMwl6gKdIAE1q3yxThZrjFnk9b9f/SsBg+4XG/ozQJyABNAcdMHh4I71SNvoEJICGXsBZ4pDXmQ19AhJAQy/gLHE/jD7ncNG1zfkD9AlIAI2zA5eHLxDoE5AAmm/3gIci0ScgATTaA2gOEmD5Rm2gTyDWPzIwEkCzAhpCFR9IKOz7AAAAAElFTkSuQmCC")

SHOP_PRODUCTS = [
    ("Kaffeemaschine Barista Pro", "coffee", "Kaffeemaschinen", "4.8", 1299.0),
    ("Wasserkocher Rapid 2000", "kettle", "Küche", "4.5", 89.90),
    ("Toaster Classic 2", "toaster", "Frühstück", "4.2", 49.95),
    ("Espressomühle M50", "grinder", "Kaffee", "4.7", 219.00),
    ("Milchaufschäumer Air", "frother", "Kaffee", "4.1", 39.90),
    ("Filterkaffeemaschine Pure", "drip", "Kaffee", "4.4", 74.50),
    ("Wasserkocher Compact", "kettle-c", "Küche", "4.0", 34.99),
    ("Espressotassen Set 6", "cups", "Zubehör", "4.6", 24.90),
]

PLAN_SHOP = {
    "summary": "Produktkarten mit Titel, Preis und Link",
    "item_selector": "article.product-card",
    "fields": [
        {"name": "titel", "selector": "h3.product-title", "attr": "text", "type": "text"},
        {"name": "preis", "selector": ".price", "attr": "text", "type": "price"},
        {"name": "link", "selector": "a.product-link", "attr": "href", "type": "url"},
    ],
    "key_field": "titel",
    "wait_ms": 400,
    "wait_selector": "#produktliste",
}

PLAN_NEWS = {
    "summary": "Nachrichtenartikel mit Titel, Datum, Teaser und Link",
    "item_selector": "article.news-item",
    "fields": [
        {"name": "titel", "selector": "h3 a", "attr": "text", "type": "text"},
        {"name": "datum", "selector": "time", "attr": "text", "type": "text"},
        {"name": "teaser", "selector": "p.teaser", "attr": "text", "type": "text"},
        {"name": "link", "selector": "h3 a", "attr": "href", "type": "url"},
    ],
    "key_field": "titel",
    "wait_ms": 200,
    "wait_selector": "",
}

NEWS_ITEMS = [
    ("Wärmepumpen-Förderung 2027: Was sich ändert", "2026-12-26", "Neue Förderrichtlinie tritt im Januar in Kraft – ein Überblick."),
    ("Strompreise sinken leicht zum Jahreswechsel", "2026-12-25", "Mehrere Versorger senken ihre Grundversorgungstarife."),
    ("Balkonkraftwerke: Neue Regeln für Steckersolar", "2026-12-24", "Was Betreiber ab 2027 beachten müssen."),
    ("Speicherpreise fallen weiter", "2026-12-23", "Heimspeicher sind günstiger als je zuvor."),
    ("Netzbetreiber melden Rekord bei Solarstrom", "2026-12-22", "Im Dezember wurde so viel Solarstrom erzeugt wie nie zuvor."),
]


def _price_value(text: str) -> float:
    cleaned = text.replace(".", "").replace(",", ".")
    try:
        return float(cleaned.replace("€", "").strip())
    except ValueError:
        return 0.0


def shop_html() -> str:
    cards = []
    for title, sku, category, rating, price in SHOP_PRODUCTS:
        price_text = STATE["coffee_price"] if sku == "coffee" else f"{price:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        cards.append(
            f'<article class="product-card" data-sku="{sku}">'
            f'<span class="badge">{category}</span>'
            f'<h3 class="product-title">{title}</h3>'
            f'<div class="rating" aria-label="{rating} von 5">{rating} ★</div>'
            f'<span class="price" data-base="{_price_value(price_text):.2f}">{price_text}</span>'
            f'<a class="product-link" href="/produkt/{sku}">Details ansehen</a>'
            f"</article>"
        )
    return (
        "<!doctype html><html lang='de'><head><title>Beispiel-Shop – Küche &amp; Kaffee</title>"
        "<script>window.__tracking = '" + ("a" * 4000) + "';</script>"
        "<style>.product-card{display:grid}.cookie{position:fixed}</style></head><body>"
        '<div class="cookie-consent" style="display:none" onclick="closeCookie()">Wir nutzen Cookies</div>'
        "<header><h1>Beispiel-Shop</h1><nav><a href='/'>Start</a> <a href='/produkte'>Produkte</a></nav></header>"
        "<main><section id='produktliste'>" + "".join(cards) + "</section></main>"
        "<footer>" + "".join(f"<p>Fußzeile {i}</p>" for i in range(12)) + "</footer>"
        "</body></html>"
    )


def news_html() -> str:
    items = []
    for index, (title, date, teaser) in enumerate(NEWS_ITEMS):
        items.append(
            f'<article class="news-item"><h3><a href="/artikel/{index + 1}">{title}</a></h3>'
            f'<time datetime="{date}">{date}</time><p class="teaser">{teaser}</p></article>'
        )
    return (
        "<!doctype html><html lang='de'><head><title>Energie-Nachrichten</title></head><body>"
        "<header><h1>Energie-Nachrichten</h1></header>"
        "<main class='news-list'>" + "".join(items) + "</main></body></html>"
    )


def generic_html(url: str) -> str:
    return (
        "<!doctype html><html><head><title>Seite</title></head><body>"
        f"<main><h1>Seite</h1><p>Inhalt von {url}</p></main></body></html>"
    )


def _plan_for(prompt_text: str) -> dict:
    lowered = prompt_text.lower()
    if "news.example" in lowered or "nachricht" in lowered or "artikel" in lowered:
        return PLAN_NEWS
    return PLAN_SHOP


class Handler(BaseHTTPRequestHandler):
    server_version = "ScrapeWachtMock/1.0"

    def log_message(self, fmt: str, *args) -> None:  # leise im Harness
        if "--verbose" in sys.argv:
            super().log_message(fmt, *args)

    def _send_json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, status: int, text: str, content_type: str = "text/html; charset=utf-8", headers: dict | None = None) -> None:
        self._send_bytes(status, text.encode("utf-8"), content_type=content_type, headers=headers)

    def _send_bytes(self, status: int, body: bytes, content_type: str = "application/octet-stream", headers: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _read_raw(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length > 0 else b""

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/_health":
            return self._send_json(200, {"status": "ok"})
        if parsed.path == "/_state":
            return self._send_json(
                200,
                {
                    "content_calls": STATE["content_calls"],
                    "chat_calls": STATE["chat_calls"],
                    "screenshot_calls": STATE["screenshot_calls"],
                    "telegram_messages": STATE["telegram_messages"],
                    "ntfy_messages": STATE["ntfy_messages"],
                    "coffee_price": STATE["coffee_price"],
                },
            )
        if parsed.path.startswith("/v1/models"):
            return self._send_json(
                200,
                {
                    "data": [
                        {"id": "openai/gpt-4o-mini", "name": "OpenAI GPT-4o mini", "context_length": 128000, "pricing": {"prompt": "0.00000015", "completion": "0.0000006"}},
                        {"id": "google/gemini-2.5-flash", "name": "Google Gemini 2.5 Flash", "context_length": 1000000, "pricing": {"prompt": "0.0000003", "completion": "0.0000025"}},
                        {"id": "anthropic/claude-3.5-haiku", "name": "Anthropic Claude 3.5 Haiku", "context_length": 200000, "pricing": {"prompt": "0.0000008", "completion": "0.000004"}},
                        {"id": "mock/model-x", "name": "Mock Model X", "context_length": 32000, "pricing": {"prompt": "0", "completion": "0"}},
                    ]
                },
            )
        if parsed.path.startswith("/v1/key"):
            if not (self.headers.get("Authorization") or "").startswith("Bearer "):
                return self._send_json(401, {"error": {"message": "No auth credentials found"}})
            return self._send_json(200, {"data": {"label": "mock-key", "limit": None, "usage": 0, "is_free_tier": True}})
        if parsed.path in ("/", "/docs"):
            return self._send_text(200, "<html><body><h1>ScrapeWacht Mock-Stack</h1></body></html>")
        return self._send_json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        raw = self._read_raw()
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}

        if parsed.path == "/_control":
            for key in ("coffee_price", "token"):
                if key in body:
                    STATE[key] = str(body[key])
            return self._send_json(200, {"ok": True, "state": {"coffee_price": STATE["coffee_price"]}})

        if parsed.path == "/screenshot":
            token = (query.get("token") or [""])[0]
            if token != STATE["token"]:
                return self._send_json(401, {"message": "invalid token"})
            STATE["screenshot_calls"] += 1
            return self._send_bytes(
                200,
                TINY_PNG,
                content_type="image/png",
                headers={
                    "X-Response-URL": str(body.get("url") or ""),
                    "X-Response-Code": "200",
                },
            )

        if parsed.path.startswith("/bot") and parsed.path.endswith("/sendMessage"):
            token = parsed.path[len("/bot"): -len("/sendMessage")]
            chat_id = body.get("chat_id")
            message = str(body.get("text") or "")
            if not token or not chat_id or not message:
                return self._send_json(400, {"ok": False, "description": "token, chat_id and text required"})
            STATE["telegram_messages"].append({"token": token, "chat_id": str(chat_id), "text": message})
            return self._send_json(200, {"ok": True, "result": {"message_id": len(STATE["telegram_messages"])}})

        if parsed.path.startswith("/ntfy/"):
            topic = unquote(parsed.path[len("/ntfy/"):]).strip("/")
            message = raw.decode("utf-8", errors="replace")
            if not topic or not message:
                return self._send_text(400, "bad request", content_type="text/plain; charset=utf-8")
            STATE["ntfy_messages"].append(
                {"topic": topic, "text": message, "title": self.headers.get("Title") or ""}
            )
            return self._send_text(200, "ok", content_type="text/plain; charset=utf-8")

        if parsed.path == "/content":
            token = (query.get("token") or [""])[0]
            if token != STATE["token"]:
                return self._send_json(401, {"message": "invalid token"})
            STATE["content_calls"] += 1
            if "html" in body:
                return self._send_text(200, str(body["html"]), headers={"X-Response-Code": "200"})
            target = str(body.get("url") or "")
            if "news.example" in target:
                html, final = news_html(), target
            elif "shop.example" in target or "beispiel-shop" in target:
                html, final = shop_html(), target
            else:
                html, final = generic_html(target), target
            return self._send_text(
                200,
                html,
                headers={"X-Response-URL": final, "X-Response-Code": "200"},
            )

        if parsed.path == "/v1/chat/completions":
            auth = self.headers.get("Authorization") or ""
            if not auth.startswith("Bearer ") or len(auth) < 10:
                return self._send_json(401, {"error": {"message": "Invalid API key"}})
            STATE["chat_calls"] += 1
            messages = body.get("messages") or []
            user_text = next((m.get("content", "") for m in messages if m.get("role") == "user"), "")
            plan = _plan_for(str(user_text))
            content = "```json\n" + json.dumps(plan, ensure_ascii=False) + "\n```"
            return self._send_json(
                200,
                {
                    "id": f"mock-{STATE['chat_calls']}",
                    "model": body.get("model") or "mock/model-x",
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 1234, "completion_tokens": 210, "total_tokens": 1444},
                },
            )

        return self._send_json(404, {"error": "not found"})


def main() -> None:
    parser = argparse.ArgumentParser(description="ScrapeWacht Mock-Stack")
    parser.add_argument("--port", type=int, default=9911)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--token", default="testtoken")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    STATE["token"] = args.token
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"[mock_stack] läuft auf http://{args.host}:{args.port} (Token: {args.token})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()

# 🔭 ScrapeWacht

**KI-gestütztes Web-Scraping mit Browserless & OpenRouter** – als LXC-Container auf Proxmox VE,
installierbar mit **einem Einzeiler** im Stil der Proxmox VE Community Scripts.

Seite angeben, in Klartext sagen, was du brauchst – die KI (OpenRouter) baut den Extraktionsplan
mit CSS-Selektoren, Browserless rendert die Seite inklusive JavaScript, ScrapeWacht speichert die
Daten, vergleicht sie mit dem vorherigen Lauf (Diff) und holt sie per Cron-Zeitplan automatisch neu.
Bei Änderungen oder Fehlern schickt ScrapeWacht auf Wunsch eine Nachricht per **Telegram** oder **ntfy**;
liefert ein Lauf 0 Einträge, gibt es automatisch einen **Diagnose-Screenshot** zur Fehlersuche.

![Vorschaubild der ScrapeWacht-Web-UI](docs/preview.png)

<details>
<summary>Mobile Ansicht (390×844)</summary>

![Mobile Ansicht](docs/preview-mobile.png)

</details>

## 🚀 Installation (Einzeiler auf dem Proxmox-Host)

```bash
bash -c "$(wget --no-cache -qLO - https://raw.githubusercontent.com/HatchetMan111/BrowserLessWachtServer/main/install/scrapewacht.sh)"
```

Das Script:

1. erstellt einen **unprivilegierten Debian-13-LXC** (`scrapewacht`, 1 vCPU / 1024 MB RAM / 6 GB Disk,
   DHCP, `onboot=1`, Autostart nach Reboot)
2. installiert Python 3 + venv und die Abhängigkeiten (FastAPI, uvicorn, httpx, BeautifulSoup4, APScheduler)
3. holt den Code aus diesem Repo (inkl. **vorgebautem React/Vite-Frontend** – im Container ist kein Node/Build nötig)
4. richtet den gehärteten systemd-Service `scrapewacht` ein (Bind auf `0.0.0.0:8799`)
5. **verifiziert sich selbst**: `systemctl is-active` + HTTP-Check auf `/health` (`{"status":"ok","app":"scrapewacht"}`)
6. gibt die URL mit Container-IP aus

**Ressourcen:** Browserless läuft woanders – im ScrapeWacht-Container läuft nur FastAPI, SQLite,
Scheduler und HTML-Parsing. Daher reichen 1 vCPU / 1024 MB / 6 GB. Bei sehr großen Seiten oder vielen
parallelen Läufen: `CPU=2 RAM=2048` setzen.

| Lastprofil | vCPU | RAM | Disk |
|---|---|---|---|
| Standard (empfohlen) | 1 | 1024 MB | 6 GB |
| Viele/lange Läufe | 2 | 2048 MB | 10 GB |

### Optionen

```bash
# Update / Status / Entfernen (Container-ID wird automatisch über den Hostnamen gefunden)
bash -c "$(wget --no-cache -qLO - https://raw.githubusercontent.com/HatchetMan111/BrowserLessWachtServer/main/install/scrapewacht.sh)" -- --update
bash -c "$(wget --no-cache -qLO - https://raw.githubusercontent.com/HatchetMan111/BrowserLessWachtServer/main/install/scrapewacht.sh)" -- --status
bash -c "$(wget --no-cache -qLO - https://raw.githubusercontent.com/HatchetMan111/BrowserLessWachtServer/main/install/scrapewacht.sh)" -- --uninstall --yes
```

Weitere Optionen: `--id <CTID>`, `--port <Port>`, `--force`, `--yes`, `--debug`, `--non-interactive`.
Nicht-interaktiv per Umgebungsvariablen: `CTID CPU RAM DISK STATIC_IP GATEWAY STORAGE TEMPLATE_STORAGE CT_PASSWORD PORT`.
Der Installer ist **idempotent**: läuft er erneut auf einem ScrapeWacht-Container, macht er ein Update
(Code + venv neu, **Daten und `.env` bleiben erhalten**), statt den Container neu anzulegen.

## 🧰 Voraussetzungen

ScrapeWacht ist die Steuerzentrale – zwei Dienste werden in der UI verbunden:

| Dienst | Zweck | Woher |
|---|---|---|
| **Browserless** | lädt Webseiten als Headless-Chromium (JavaScript gerendert) | z. B. Community-Script `browserless` in eigenem LXC, Port 3000; Token steht dort in `/opt/browserless_data/.env` (`TOKEN`) |
| **OpenRouter** | KI-Modell erstellt den Extraktionsplan (CSS-Selektoren) aus HTML + Ziel | API-Key auf openrouter.ai/keys, günstiges Modell z. B. `openai/gpt-4o-mini` oder `google/gemini-2.5-flash` |

Beides trägst du **in der Web-UI unter Einstellungen** ein (mit „Verbindung testen“ / „Key testen“).
Die Werte bleiben im Container (SQLite) und werden in der UI nur maskiert angezeigt.

## 🖥️ So funktioniert es

1. **Einstellungen** → Browserless-URL + Token und OpenRouter-Key + Modell speichern, Verbindung testen.
2. **Neuer Scraper** → URL und Ziel in Klartext, z. B. „Alle Produktnamen und Preise auf dieser Seite“.
   - Browserless rendert die Seite (`/content`), ScrapeWacht bereinigt das HTML (Scripts, Styles, Rausch-Knoten raus).
   - OpenRouter erzeugt einen **Extraktionsplan**: `item_selector`, `fields` (Name, CSS-Selektor, Attribut, Typ `text|price|number|url|html`), `key_field`, `wait_ms`, `wait_selector`.
   - Vorschau-Tabelle zeigt die ersten Einträge; mit Feedback („Preise fehlen“) fragt man die KI erneut; Plan-JSON ist editier- und testbar.
   - Der Plan-JSON-Editor ist direkt testbar: „Weiter zu Zeitplan“ übernimmt Änderungen erst nach einem
     Testlauf gegen die Seite (Fehler werden am Editor angezeigt, statt still einen kaputten Plan zu speichern).
3. **Zeitplan** → Manuell, stündlich, alle 6 Stunden, täglich 06:00, wöchentlich oder eigener Cron-Ausdruck (5 Felder, Zeitzone Europe/Berlin).
4. **Job-Detail** → „Jetzt holen“, Lauf-Historie, Datentabelle mit Suche, **Diff zum vorherigen Lauf**
   (neu / entfernt / geändert, z. B. Preis alt → neu), CSV-/JSON-Export, Plan-Editor, KI-Plan neu erzeugen,
   Schalter **„Meldet“ / „Stumm“** für Benachrichtigungen.
5. **Benachrichtigungen** (optional, in den Einstellungen) → **Telegram** (Bot-Token + Chat-ID) und/oder **ntfy**
   (Server-URL + Topic): Meldung bei Änderungen („1 geändert · Preis 1.299 → 1.249“) und bei fehlgeschlagenen Läufen.
   Der erste Lauf eines Jobs meldet nichts (keine Basis zum Vergleichen), leere Änderungen ebenso wenig;
   je Job abschaltbar. „Testnachricht senden“ prüft die konfigurierten Kanäle sofort.
6. **Fehlersuche** → Liefert ein Lauf 0 Einträge, speichert ScrapeWacht automatisch einen **Diagnose-Screenshot**
   der Seite (Ansicht im Job-Detail) und zeigt **Warnungen** direkt am Lauf an (z. B. HTTP 404, Selektor nicht gefunden,
   Screenshot fehlgeschlagen).
7. **Dashboard** → alle Scraper mit letztem Status, Eintragszahl, Diff-Chips, nächstem Lauf; „Jetzt holen“ direkt aus der Übersicht.

## 🔌 REST-API (für Agenten, Skripte, n8n …)

Die vollständige OpenAPI-Doku mit „Try it out“ liegt unter `http://<CT-IP>:8799/docs`.
Alles ist ohne zusätzliche Auth im LAN erreichbar (siehe Sicherheit).

**Schnellstart – URL + Ziel → Daten, ohne Job anzulegen:**

```bash
curl -X POST http://<CT-IP>:8799/api/quick \
  -H 'Content-Type: application/json' \
  -d '{"url":"https://beispiel-shop.de/produkte","goal":"Alle Produktnamen und Preise"}'
# optional: "save": true (legt Job an), "cron": "0 */6 * * *", "name": "Shop"
```

**Job anlegen, auslösen und letzte Daten holen:**

```bash
# Job anlegen (Plan aus /api/quick oder /api/preview)
curl -X POST http://<CT-IP>:8799/api/jobs -H 'Content-Type: application/json' -d '{
  "name": "Shop Preise",
  "url": "https://beispiel-shop.de/produkte",
  "goal": "Alle Produktnamen und Preise",
  "plan": { ... },
  "cron": "0 6 * * *",
  "notify": true
}'

# Job sofort ausführen (liefert den Lauf inkl. Daten + Diff zurück)
curl -X POST http://<CT-IP>:8799/api/jobs/1/run

# Letzten Lauf eines Jobs abrufen
curl http://<CT-IP>:8799/api/jobs/1/latest
```

| Endpunkt | Zweck |
|---|---|
| `GET /health` | Healthcheck (`{"status":"ok","app":"scrapewacht"}`) |
| `GET /api/meta` | Version, Konfigstatus, Statistiken, Beispiel-Ziele |
| `GET/PUT /api/settings` | Einstellungen lesen/speichern (Secrets maskiert) |
| `POST /api/settings/test/browserless`, `POST /api/settings/test/openrouter` | Verbindung/Key testen |
| `POST /api/settings/test/notify` | Testnachricht an alle konfigurierten Benachrichtigungskanäle (Telegram/ntfy); liefert Ergebnis pro Kanal |
| `GET /api/models` | OpenRouter-Modellliste (`?refresh=true`) |
| `POST /api/preview` | URL + Ziel → KI-Plan + Vorschau-Einträge (`feedback`, `previous_plan` für Verbesserungen) |
| `POST /api/extract` | URL + fertiger Plan → Einträge (ohne KI) |
| `POST /api/quick` | URL + Ziel → Plan + Daten (optional `save: true`) |
| `GET/POST /api/jobs`, `GET/PATCH/DELETE /api/jobs/{id}` | Jobs verwalten |
| `POST /api/jobs/{id}/run` | Job sofort ausführen (synchron, inkl. Ergebnis) |
| `GET /api/jobs/{id}/runs`, `GET /api/jobs/{id}/latest` | Lauf-Historie / letzter Lauf |
| `GET /api/runs/{id}`, `GET /api/runs/{id}/export?format=csv\|json` | Lauf-Details (inkl. `warnings`, `has_screenshot`) / Export |
| `GET /api/runs/{id}/screenshot` | Diagnose-Screenshot eines leeren Laufs (PNG, `404` wenn keiner existiert) |
| `GET /docs`, `GET /openapi.json` | Swagger-UI / OpenAPI |

### Plan-Schema (für eigene Pläne oder Agenten)

```json
{
  "summary": "Produktkarten mit Titel, Preis und Link",
  "item_selector": "article.product-card",
  "fields": [
    {"name": "titel", "selector": "h3.product-title", "attr": "text", "type": "text"},
    {"name": "preis", "selector": ".price", "attr": "text", "type": "price"},
    {"name": "link", "selector": "a.product-link", "attr": "href", "type": "url"}
  ],
  "key_field": "titel",
  "wait_ms": 1500,
  "wait_selector": "",
  "max_items": 200
}
```

- `item_selector` leer = ein einzelner Datensatz (Felder beziehen sich auf die ganze Seite).
- `attr`: `text`, `html`, `href`, `src` oder ein beliebiges HTML-Attribut; `type`: `text`, `price` (deutsche/englische Preise → Zahl), `number`, `url` (relative URLs werden aufgelöst), `html`.
- `key_field` identifiziert Einträge über Läufe hinweg für den Diff (Fallback: erstes Feld), doppelte Schlüssel werden durchnummeriert.
- Grenzen: max. 12 Felder, 500 Einträge pro Lauf (Standard 200), Wartezeit bis 15 s.

## 💾 Daten, Backup & Konfiguration

- Alles liegt im Container unter `/opt/scrapewacht/data/scrapewacht.db` (SQLite: Einstellungen, Jobs, Läufe inkl. Daten und Diffs; max. 200 Läufe pro Job).
- Diagnose-Screenshots liegen unter `/opt/scrapewacht/data/screenshots/run-<Lauf-ID>.png` (nur für Läufe mit 0 Einträgen, max. ein Bild pro Lauf).
- `.env` unter `/opt/scrapewacht/.env` (Rechte `600`, Dienstuser `scrapewacht`) enthält Pfade/Port/Zeitzone – **Daten und `.env` bleiben bei `--update` erhalten**.
- Bestehende Datenbanken werden beim Start automatisch migriert (`jobs.notify`, `runs.warnings_json`, `runs.screenshot`); ein Backup vor dem Update ist trotzdem nie verkehrt.
- Optional lassen sich Keys auch per Umgebung setzen: `BROWSERLESS_URL`, `BROWSERLESS_TOKEN`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `NTFY_URL`, `NTFY_TOPIC`; Werte aus der UI haben Vorrang. Weitere Variablen: `SCRAPEWACHT_TZ`, `SCRAPEWACHT_HTTP_TIMEOUT` (Standard 60 s), `OPENROUTER_BASE_URL` (z. B. für einen eigenen Proxy), `TELEGRAM_BASE_URL` (Standard `https://api.telegram.org`, für Proxys/Tests), `SCRAPEWACHT_SCREENSHOTS` (Standard `data/screenshots`).
- Backup: `pct exec <CTID> -- tar czf - -C /opt/scrapewacht data > scrapewacht-backup.tgz` (oder Proxmox-Backup des Containers).

## 🔒 Sicherheit & Grenzen

- **Kein Login** – ScrapeWacht ist für das LAN gedacht. Nicht direkt ins Internet stellen; falls nötig, Reverse-Proxy mit Auth davor.
- Keys/Token liegen nur im Container (SQLite bzw. `.env`) und werden nie ins Frontend ausgeliefert (nur maskierte Hinweise), nicht geloggt. Wer Zugriff auf die UI hat, kann die gespeicherten Schlüssel nutzen (nicht aber im Klartext lesen).
- Browserless-Token und OpenRouter-Key werden bei jeder Anfrage nur server-seitig verwendet; die Seite selbst wird von Browserless geladen (damit erreicht Browserless beliebige URLs – Netzwerkzugang des Browserless-Containers beachten).
- **Nur Kernfunktionen**: ScrapeWacht nutzt Browserless `/content` (rendern) und OpenRouter `/chat/completions`. Premium-Routen des Browserless-Cloud-Dienstes (`/crawl`, `/search`, `/unblock` mit CAPTCHA-Umgehung) sind im Open-Source-Build nicht vorhanden.
- **Keine Klicks/Logins**: ScrapeWacht kann warten (`wait_ms`, `wait_selector`), aber keine Buttons klicken oder Formulare ausfüllen. Seiten mit Bot-Schutz/Captcha oder Consent-Pflicht liefern ggf. keine Daten – die KI meldet das dann als Problem.
- **Kosten**: Jeder KI-Aufruf (Vorschau, Feedback, Neu-Erzeugen) geht über deinen OpenRouter-Key; Läufe selbst verursachen keine KI-Kosten (nur Browserless-Last). Große/träge Seiten brauchen `wait_ms` oder `wait_selector`.
- **Scraping-Recht**: nur Seiten scrapen, deren Nutzung du darfst; Robot-Regeln/AGB und Rate-Limits respektieren.

## 🧪 Tests / Verifikation

| Test | Ergebnis |
|---|---|
| Backend `pytest` (`harness/test_api.py`: Parser, Preis-Erkennung, Plan-Validierung, Extraktion, Diff, API, Scheduler, Export, Settings, Benachrichtigungen, Screenshot, Migration) | **35 passed** |
| UI-E2E + Layout + PWA + Offline (`harness/ui_check.py`, Playwright, Mock-Stack) | **237 passed, 0 failed** – Mobile 320–430 px, Desktop 768–1920 px, Inputs ≥ 16 px, Touch-Ziele ≥ 40 px, :focus-visible, Manifest/Icons/Service Worker, Offline-Shell + klare Meldung, Benachrichtigungs-Einstellungen + Testnachricht + Telegram/ntfy-Meldung bei Änderung/Fehler, Notify-Schalter, Diagnose-Screenshot + Warnungen bei 0 Einträgen |
| Mock-PVE-Harness (`harness/run.sh`: Install, Storage-Fallback, One-Liner-Formen, Update, Status, Uninstall, ERR-Trap, ID-Kollision …) | **75 Checks grün** |
| `bash -n` + `shellcheck -S warning install/scrapewacht.sh` | grün |
| Live-Test auf ProxSmartHome (26.12.2026) | **veröffentlichter GitHub-One-Liner** getestet: CT 112 `scrapewacht` @ 10.120.1.184:8799 – Install v1.0.0 (Reboot, Update, Status, Uninstall, UI/PWA 19/19) und Update auf **v1.1.0** (DB-Migration, `.env` erhalten, UI 9/9) grün (Details unten) |

### Live-Test auf ProxSmartHome (26.12.2026)

- **Host:** ProxSmartHome (PVE 9.1.1, 10.120.1.11). Getestet über den **veröffentlichten GitHub-One-Liner** `https://raw.githubusercontent.com/HatchetMan111/BrowserLessWachtServer/main/install/scrapewacht.sh` (Commit `7317174`; Raw-Link HTTP 200, SHA-256 identisch mit dem lokalen Stand).
- **Installation (frisch, veröffentlichter One-Liner, `--non-interactive`):** Exit 0; CT **112** (`scrapewacht`), **10.120.1.184**, Port **8799**; 1 vCPU / 1024 MB RAM / 6 GB Disk auf `local` (automatischer Fallback, weil der Thin-Pool die 25-%-Reserve nicht freihatte); `unprivileged: 1`, `onboot: 1`, `features: nesting=1,keyctl=1`; Repo im Container: `origin = https://github.com/HatchetMan111/BrowserLessWachtServer`; `.env` `scrapewacht:scrapewacht 600`, `data` `750`.
- **Verifikation:** `systemctl is-active scrapewacht` = `active` (auch `enabled`); `/health` → `200 {"status":"ok","app":"scrapewacht","version":"1.0.0"}`; `/` 200 `text/html`; `/manifest.webmanifest` 200 `application/manifest+json`; `/sw.js` 200; `/docs` 200; `/openapi.json` enthält `/api/quick` und `/api/jobs`.
- **Reboot-Test:** `pct reboot 112` → Service wieder `active`, `/health` 200, neue Uptime bestätigt, IP unverändert, `onboot: 1`.
- **Update-Test (veröffentlichter One-Liner, `--update`, ohne CTID → Auto-Erkennung über Hostname):** Exit 0; zuvor per API angelegte Einstellungen und Cron-Job (next_run 27.12. 06:00) erhalten; SHA-256 von `/opt/scrapewacht/data/scrapewacht.db` (`0b6f5527…`) und `.env` (`8a204690…`) vorher/nachher identisch; nach dem Update auf Commit `7317174` nochmals `--update` (Auto-Erkennung) → Exit 0, Service + Health grün. Testdaten danach aufgeräumt.
- **Status-Test (veröffentlichter One-Liner, `--status`, ohne CTID):** Exit 0, `[INFO] Container 112 (scrapewacht) automatisch gefunden`, `Service: active`, `HTTP: 200 -> http://10.120.1.184:8799/health`.
- **Uninstall-Test (veröffentlichter One-Liner, `--uninstall --yes`):** am früheren Test-Container CT 109 ausgeführt → Exit 0, `[ OK ] Container 109 (ScrapeWacht) entfernt.`; `pct list` zeigt danach nur noch CT 112. Dabei gefunden und in Commit `7317174` behoben: `pct stop <id> --timeout 60` ist auf PVE 9.1 ein Parse-Fehler → neuer `stop_container()`-Helfer stoppt ohne Option und wartet auf den Status; der Mock im Harness bildet das jetzt nach (75 Checks grün).
- **Live-UI/PWA (Playwright):** 19/19 Checks – 1440, 390 und 320 px auf `/`, `/neu`, `/einstellungen` ohne horizontales Scrollen und ohne JS-Fehler; `/docs` + `/openapi.json`; Manifest + Icons laden; Service Worker und Offline-Shell + klare Meldung „Keine Verbindung zum Server“ über SSH-Tunnel auf `localhost` (Secure Context) verifiziert.
- **Update auf v1.1.0 (26.12.2026, veröffentlichter One-Liner, `--update`, ohne CTID):** Commit `e1fea56` (Raw-Link HTTP 200, SHA-256 `0ead0f40…` identisch mit lokal), Exit 0, Auto-Erkennung `Container 112 (scrapewacht)`; `/health` + `/api/meta` → `version: "1.1.0"`; Service `active` + `enabled`; `.env` vorher/nachher identisch (`8a204690…`); DB `f80b1d42…` → `ad5d1d08…` – neue Spalten `jobs.notify`, `runs.warnings_json`, `runs.screenshot` wurden beim Start automatisch migriert; `/sw.js` liefert Cache `scrapewacht-shell-v1.1.0`; `POST /api/settings/test/notify` ohne Konfiguration → `412` mit klarer Meldung („Keine Benachrichtigung konfiguriert …“); `GET /api/runs/9999/screenshot` → `404`.
- **Live-UI v1.1.0 (Playwright):** 9/9 Checks – `/`, `/neu`, `/einstellungen` auf 1440, 390 und 320 px ohne horizontales Scrollen und ohne JS-Fehler; Karte „Benachrichtigungen“ mit Telegram-/ntfy-Feldern vorhanden; Sidebar zeigt `v1.1.0`.
- **Stand der Live-Instanz:** v1.1.0, Einstellungen sind bewusst leer (noch keine Browserless-/OpenRouter-/Telegram-/ntfy-Zugänge hinterlegt), Test-Jobs wurden entfernt. Nach dem Eintragen der Keys ist der erste Scraper unter `/neu` in ~30 s einsatzbereit.

Reproduzieren (lokal, ohne echte Keys – Mock-Stack liefert Browserless- und OpenRouter-Antworten):

```bash
# Terminal 1: Mock-Stack (Browserless, OpenRouter, Screenshot, Telegram, ntfy)
python3 harness/mock_stack.py --port 9911 &
# Terminal 2: Backend mit Temp-DB
SCRAPEWACHT_DATA=/tmp/sw SCRAPEWACHT_DB=/tmp/sw/ui.db SCRAPEWACHT_SCREENSHOTS=/tmp/sw/screenshots \
  SCRAPEWACHT_DIST=$PWD/app/frontend/dist \
  OPENROUTER_BASE_URL=http://127.0.0.1:9911/v1 TELEGRAM_BASE_URL=http://127.0.0.1:9911 \
  python3 -m uvicorn --app-dir app/backend main:app --port 8799 &
# UI-Check inkl. Vorschaubilder (Mock-Stack auf 9911)
python3 harness/ui_check.py --base http://127.0.0.1:8799 --save-previews \
  --mock-control http://127.0.0.1:9911/_control --mock-state http://127.0.0.1:9911/_state \
  --notify-url http://127.0.0.1:9911/ntfy
# Backend-Tests (ohne globale pytest-Plugins)
cd app/backend && PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest
# Installer-Harness
bash harness/run.sh
```

Hinweis: Im LAN-HTTP (`http://<CT-IP>:8799`) ist das kein Secure Context – Manifest, Icons und
iOS-Web-Clip funktionieren, Service Worker/echte PWA-Installierbarkeit und Offline-Shell brauchen
HTTPS (Reverse-Proxy) oder `localhost` (z. B. SSH-Tunnel `ssh -L 8799:<CT-IP>:8799 root@<PVE-Host>`).
Ohne Netz zeigt die App die gecachte Shell + klare Meldung „Keine Verbindung zum Server“ (online-only, keine Fake-Daten).

## 🗂️ Repo-Layout

```
install/scrapewacht.sh      Host-Installer (Ziel des Einzeilers, Update/Status/Uninstall)
deploy/scrapewacht.service  systemd-Unit
app/backend/                FastAPI: main.py, db.py, extract.py, ai_plan.py, browserless.py,
                            openrouter.py, notify.py, runner.py, scheduler.py, settings_store.py, config.py
app/frontend/               React/Vite-Frontend (src/, public/ inkl. Manifest + sw.js)
app/frontend/dist/          vorgebautes Frontend (wird vom Backend ausgeliefert)
harness/                    test_api.py, ui_check.py, mock_stack.py, run.sh (Mock-PVE), make_icons.py
docs/                       Vorschaubilder der Web-UI
```

## 🧯 Bekannte Stolpersteine

| Problem | Ursache / Lösung |
|---|---|
| „Browserless hat den Token abgelehnt“ | Token aus `/opt/browserless_data/.env` im Browserless-Container kopieren; in Einstellungen neu speichern und „Verbindung testen“ |
| Browserless nicht erreichbar | URL prüfen (mit `http://`, Port 3000), Netzwerk/Firewall zwischen den Containern |
| KI liefert 0 Einträge / „Problem: …“ | Ziel konkreter formulieren, URL prüfen (richtige Unterseite?), in der Plan-Vorschau „KI verbessern“ mit Feedback nutzen oder Plan-JSON anpassen. Bei Läufen mit 0 Einträgen zeigt das Job-Detail automatisch den Diagnose-Screenshot und die Warnungen des Laufs |
| Keine Benachrichtigung angekommen | In den Einstellungen „Testnachricht senden“ nutzen (zeigt ✅/❌ je Kanal); der erste Lauf eines Jobs und Läufe ohne Änderung melden absichtlich nichts; im Job-Kopf muss „Meldet“ stehen (nicht „Stumm“) |
| Seite lädt Daten verzögert | `wait_ms` (bis 15000) und/oder `wait_selector` (CSS-Selektor auf ein Datenelement) im Plan setzen |
| Preise werden nicht als Zahl erkannt | `type: "price"` beim Feld setzen; Parser versteht `1.299,00 €`, `89,- €`, `€ 12.99`, `1,299.00` |
| Neue Spalte fehlt im Diff | Plan speichern und einmal neu holen; `key_field` sollte stabil/eindeutig sein |
| `pct create` / Storage voll | Installer wählt automatisch Storage mit Reserve (Thin-Pool nur mit 25 %/min. 5 GB frei), sonst `STORAGE=local` o. Ä. setzen |
| Web-UI im Browser noch alt | `Ctrl+Shift+R` bzw. Service Worker im LAN-HTTP nicht aktiv; nach Update hilft Hard-Reload |

## 📄 Lizenz

[MIT](LICENSE) – viel Spaß beim Scrapen.

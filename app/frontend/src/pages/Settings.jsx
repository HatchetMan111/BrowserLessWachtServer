import React, { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import Icon from '../icons.jsx'
import { Field, Notice, Spinner } from '../ui.jsx'

const MODEL_EXAMPLES = ['openai/gpt-4o-mini', 'google/gemini-2.5-flash', 'anthropic/claude-3.5-haiku']

function describeNotifyResults(res) {
  const parts = []
  const results = res.results || {}
  for (const [channel, label] of [['telegram', 'Telegram'], ['ntfy', 'ntfy']]) {
    const item = results[channel]
    if (!item) continue
    parts.push(item.ok ? `✅ ${label}` : `❌ ${label}: ${item.error || 'Fehler'}`)
  }
  return `Testnachricht: ${parts.join(' · ')}`
}

export default function Settings({ settings, refreshSettings }) {
  const [loaded, setLoaded] = useState(false)
  const [bUrl, setBUrl] = useState('')
  const [bToken, setBToken] = useState('')
  const [oKey, setOKey] = useState('')
  const [oModel, setOModel] = useState('')
  const [tgToken, setTgToken] = useState('')
  const [tgChat, setTgChat] = useState('')
  const [ntfyUrl, setNtfyUrl] = useState('')
  const [ntfyTopic, setNtfyTopic] = useState('')
  const [msg, setMsg] = useState({ browserless: null, openrouter: null, notify: null })
  const [busy, setBusy] = useState('')
  const [models, setModels] = useState([])
  const [modelInfo, setModelInfo] = useState('')
  const [modelError, setModelError] = useState('')

  // Nur einmal initial befüllen – spätere Settings-Updates dürfen ungespeicherte Eingaben nicht überschreiben.
  useEffect(() => {
    if (!settings || loaded) return
    setBUrl(settings.browserless_url || '')
    setOModel(settings.openrouter_model || '')
    setTgChat(settings.telegram_chat_id || '')
    setNtfyUrl(settings.ntfy_url || '')
    setNtfyTopic(settings.ntfy_topic || '')
    setLoaded(true)
  }, [settings, loaded])

  function setCardMsg(card, value) {
    setMsg((prev) => ({ ...prev, [card]: value }))
  }

  async function saveBrowserless(e) {
    e.preventDefault()
    setBusy('b')
    setCardMsg('browserless', null)
    try {
      const payload = { browserless_url: bUrl.trim() }
      if (bToken.trim()) payload.browserless_token = bToken.trim()
      const updated = await api.saveSettings(payload)
      setBUrl(updated.browserless_url || '')
      setBToken('')
      await refreshSettings()
      setCardMsg('browserless', { type: 'ok', text: 'Browserless-Einstellungen gespeichert.' })
    } catch (err) {
      setCardMsg('browserless', { type: 'error', text: err.message })
    } finally {
      setBusy('')
    }
  }

  async function testBrowserless() {
    setBusy('b-test')
    setCardMsg('browserless', null)
    try {
      const res = await api.testBrowserless()
      if (res.ok) {
        setCardMsg('browserless', { type: 'ok', text: `Verbindung erfolgreich – Browserless antwortet in ${res.latency_ms} ms.` })
      } else {
        setCardMsg('browserless', { type: 'error', text: res.error || 'Test fehlgeschlagen.' })
      }
    } catch (err) {
      setCardMsg('browserless', { type: 'error', text: err.message })
    } finally {
      setBusy('')
    }
  }

  async function clearBrowserlessToken() {
    setBusy('b-clear')
    setCardMsg('browserless', null)
    try {
      await api.saveSettings({ clear_browserless_token: true })
      await refreshSettings()
      setCardMsg('browserless', { type: 'ok', text: 'Browserless-Token entfernt.' })
    } catch (err) {
      setCardMsg('browserless', { type: 'error', text: err.message })
    } finally {
      setBusy('')
    }
  }

  async function saveOpenrouter(e) {
    e.preventDefault()
    setBusy('o')
    setCardMsg('openrouter', null)
    try {
      const payload = { openrouter_model: oModel.trim() }
      if (oKey.trim()) payload.openrouter_api_key = oKey.trim()
      const updated = await api.saveSettings(payload)
      setOModel(updated.openrouter_model || '')
      setOKey('')
      await refreshSettings()
      setCardMsg('openrouter', { type: 'ok', text: 'OpenRouter-Einstellungen gespeichert.' })
    } catch (err) {
      setCardMsg('openrouter', { type: 'error', text: err.message })
    } finally {
      setBusy('')
    }
  }

  async function testOpenrouter() {
    setBusy('o-test')
    setCardMsg('openrouter', null)
    try {
      const res = await api.testOpenrouter()
      if (res.ok) {
        const parts = ['OpenRouter-Key gültig.']
        if (res.label) parts.push(`Label: ${res.label}.`)
        if (res.usage !== null && res.usage !== undefined) parts.push(`Verbrauch: ${res.usage}.`)
        setCardMsg('openrouter', { type: 'ok', text: parts.join(' ') })
      } else {
        setCardMsg('openrouter', { type: 'error', text: res.error || 'Test fehlgeschlagen.' })
      }
    } catch (err) {
      setCardMsg('openrouter', { type: 'error', text: err.message })
    } finally {
      setBusy('')
    }
  }

  async function clearOpenrouterKey() {
    setBusy('o-clear')
    setCardMsg('openrouter', null)
    try {
      await api.saveSettings({ clear_openrouter_api_key: true })
      await refreshSettings()
      setCardMsg('openrouter', { type: 'ok', text: 'OpenRouter-Key entfernt.' })
    } catch (err) {
      setCardMsg('openrouter', { type: 'error', text: err.message })
    } finally {
      setBusy('')
    }
  }

  async function saveNotifications(e) {
    e.preventDefault()
    setBusy('n')
    setCardMsg('notify', null)
    try {
      const payload = {
        telegram_chat_id: tgChat.trim(),
        ntfy_url: ntfyUrl.trim(),
        ntfy_topic: ntfyTopic.trim(),
      }
      if (tgToken.trim()) payload.telegram_bot_token = tgToken.trim()
      const updated = await api.saveSettings(payload)
      setTgChat(updated.telegram_chat_id || '')
      setTgToken('')
      setNtfyUrl(updated.ntfy_url || '')
      setNtfyTopic(updated.ntfy_topic || '')
      await refreshSettings()
      setCardMsg('notify', { type: 'ok', text: 'Benachrichtigungs-Einstellungen gespeichert.' })
    } catch (err) {
      setCardMsg('notify', { type: 'error', text: err.message })
    } finally {
      setBusy('')
    }
  }

  async function testNotify() {
    setBusy('n-test')
    setCardMsg('notify', null)
    try {
      const res = await api.testNotify()
      setCardMsg('notify', { type: res.ok ? 'ok' : 'error', text: describeNotifyResults(res) })
    } catch (err) {
      setCardMsg('notify', { type: 'error', text: err.message })
    } finally {
      setBusy('')
    }
  }

  async function clearTelegramToken() {
    setBusy('n-clear')
    setCardMsg('notify', null)
    try {
      await api.saveSettings({ clear_telegram_bot_token: true })
      await refreshSettings()
      setCardMsg('notify', { type: 'ok', text: 'Telegram-Bot-Token entfernt.' })
    } catch (err) {
      setCardMsg('notify', { type: 'error', text: err.message })
    } finally {
      setBusy('')
    }
  }

  async function loadModels() {
    setBusy('models')
    setModelError('')
    setModelInfo('')
    try {
      const res = await api.models(true)
      setModels(res.models || [])
      setModelInfo(`${res.count} Modelle geladen – im Modellfeld tippen für Vorschläge.`)
    } catch (err) {
      setModelError(err.message)
    } finally {
      setBusy('')
    }
  }

  const bConfigured = Boolean(settings?.browserless_configured)
  const oConfigured = Boolean(settings?.openrouter_configured)
  const nConfigured = Boolean(settings?.notifications_configured)

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Einstellungen</h1>
          <p className="page-sub">Zwei Dienste verbinden – Browserless rendert Seiten, OpenRouter liefert die KI.</p>
        </div>
      </div>

      <div className="settings-grid">
        <section className="card settings-card">
          <div className="card-head">
            <div className="card-title">
              <span className="card-icon"><Icon name="globe" size={20} /></span>
              <div>
                <h2>Browserless</h2>
                <p className="hint">Headless-Chromium, das die Seiten lädt und JavaScript ausführt.</p>
              </div>
            </div>
            <span className={`pill ${bConfigured ? 'pill-ok' : 'pill-muted'}`}><span className="dot" /> {bConfigured ? 'konfiguriert' : 'offen'}</span>
          </div>
          <form onSubmit={saveBrowserless} className="stack">
            <Field label="Browserless-URL" htmlFor="set-b-url" hint="z.B. http://10.120.1.50:3000 – Port 3000 des Browserless-Containers.">
              <input
                id="set-b-url"
                type="text"
                inputMode="url"
                placeholder="http://10.120.1.50:3000"
                value={bUrl}
                onChange={(e) => setBUrl(e.target.value)}
                disabled={busy !== ''}
              />
            </Field>
            <Field
              label="Browserless-Token"
              htmlFor="set-b-token"
              hint={settings?.browserless_token_set ? `Gespeichert (${settings.browserless_token_hint}) – leer lassen, um es zu behalten. Steht im Container in /opt/browserless_data/.env (TOKEN).` : 'Steht im Browserless-Container in /opt/browserless_data/.env (Variable TOKEN).'}
            >
              <input
                id="set-b-token"
                type="password"
                autoComplete="off"
                placeholder={settings?.browserless_token_set ? '•••••••• (gespeichert)' : 'Token eingeben'}
                value={bToken}
                onChange={(e) => setBToken(e.target.value)}
                disabled={busy !== ''}
              />
            </Field>
            <div className="form-actions">
              <button type="submit" className="btn btn-primary" disabled={busy !== ''}>
                {busy === 'b' ? <Spinner size={16} /> : <Icon name="save" size={16} />} Speichern
              </button>
              <button type="button" className="btn btn-ghost" onClick={testBrowserless} disabled={busy !== '' || !bConfigured}>
                {busy === 'b-test' ? <Spinner size={16} /> : <Icon name="check" size={16} />} Verbindung testen
              </button>
              {settings?.browserless_token_set && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={clearBrowserlessToken} disabled={busy !== ''}>
                  Token entfernen
                </button>
              )}
            </div>
            {msg.browserless && <Notice message={msg.browserless.text} type={msg.browserless.type} />}
          </form>
        </section>

        <section className="card settings-card">
          <div className="card-head">
            <div className="card-title">
              <span className="card-icon"><Icon name="sparkles" size={20} /></span>
              <div>
                <h2>OpenRouter</h2>
                <p className="hint">KI-Modell, das aus der Seite den Extraktionsplan (CSS-Selektoren) baut.</p>
              </div>
            </div>
            <span className={`pill ${oConfigured ? 'pill-ok' : 'pill-muted'}`}><span className="dot" /> {oConfigured ? 'konfiguriert' : 'offen'}</span>
          </div>
          <form onSubmit={saveOpenrouter} className="stack">
            <Field
              label="OpenRouter-API-Key"
              htmlFor="set-o-key"
              hint={settings?.openrouter_api_key_set ? `Gespeichert (${settings.openrouter_api_key_hint}) – leer lassen, um ihn zu behalten. Key von openrouter.ai/keys.` : 'Key auf openrouter.ai/keys erzeugen.'}
            >
              <input
                id="set-o-key"
                type="password"
                autoComplete="off"
                placeholder={settings?.openrouter_api_key_set ? 'sk-or-… (gespeichert)' : 'sk-or-v1-…'}
                value={oKey}
                onChange={(e) => setOKey(e.target.value)}
                disabled={busy !== ''}
              />
            </Field>
            <Field label="Modell" htmlFor="set-o-model" hint="Günstig und gut: openai/gpt-4o-mini oder google/gemini-2.5-flash. Modellliste über den Button laden.">
              <div className="input-with-btn">
                <input
                  id="set-o-model"
                  type="text"
                  list="model-options"
                  placeholder="openai/gpt-4o-mini"
                  value={oModel}
                  onChange={(e) => setOModel(e.target.value)}
                  disabled={busy !== ''}
                  spellCheck={false}
                />
                <button type="button" className="btn btn-ghost btn-sm" onClick={loadModels} disabled={busy !== ''}>
                  {busy === 'models' ? <Spinner size={15} /> : <Icon name="refresh" size={15} />} Modelle laden
                </button>
              </div>
              <datalist id="model-options">
                {models.map((m) => (
                  <option key={m.id} value={m.id}>{m.name}</option>
                ))}
              </datalist>
            </Field>
            <div className="example-chips">
              {MODEL_EXAMPLES.map((m) => (
                <button key={m} type="button" className="chip-btn" onClick={() => setOModel(m)} disabled={busy !== ''}>
                  {m}
                </button>
              ))}
            </div>
            {modelInfo && <p className="hint">{modelInfo}</p>}
            {modelError && <Notice message={modelError} type="error" />}
            <div className="form-actions">
              <button type="submit" className="btn btn-primary" disabled={busy !== ''}>
                {busy === 'o' ? <Spinner size={16} /> : <Icon name="save" size={16} />} Speichern
              </button>
              <button type="button" className="btn btn-ghost" onClick={testOpenrouter} disabled={busy !== '' || !settings?.openrouter_api_key_set}>
                {busy === 'o-test' ? <Spinner size={16} /> : <Icon name="key" size={16} />} Key testen
              </button>
              {settings?.openrouter_api_key_set && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={clearOpenrouterKey} disabled={busy !== ''}>
                  Key entfernen
                </button>
              )}
            </div>
            {msg.openrouter && <Notice message={msg.openrouter.text} type={msg.openrouter.type} />}
          </form>
        </section>

        <section className="card settings-card">
          <div className="card-head">
            <div className="card-title">
              <span className="card-icon"><Icon name="bell" size={20} /></span>
              <div>
                <h2>Benachrichtigungen</h2>
                <p className="hint">Optional: Meldung bei Änderungen und Fehlern – per Telegram und/oder ntfy. Ein Job, der „still“ ist, meldet nichts.</p>
              </div>
            </div>
            <span className={`pill ${nConfigured ? 'pill-ok' : 'pill-muted'}`}><span className="dot" /> {nConfigured ? 'konfiguriert' : 'optional'}</span>
          </div>
          <form onSubmit={saveNotifications} className="stack">
            <Field
              label="Telegram-Bot-Token"
              htmlFor="set-tg-token"
              hint={settings?.telegram_bot_token_set ? `Gespeichert (${settings.telegram_bot_token_hint}) – leer lassen, um es zu behalten. Bot bei @BotFather erstellen.` : 'Bot-Token von @BotFather (optional – Telegram kann auch leer bleiben).'}
            >
              <input
                id="set-tg-token"
                type="password"
                autoComplete="off"
                placeholder={settings?.telegram_bot_token_set ? '•••••••• (gespeichert)' : '123456:ABC…'}
                value={tgToken}
                onChange={(e) => setTgToken(e.target.value)}
                disabled={busy !== ''}
              />
            </Field>
            <Field label="Telegram-Chat-ID" htmlFor="set-tg-chat" hint="Deine Chat-ID (z. B. von @userinfobot) oder Gruppen-ID (beginnt mit -100…).">
              <input
                id="set-tg-chat"
                type="text"
                inputMode="numeric"
                placeholder="-1001234567890"
                value={tgChat}
                onChange={(e) => setTgChat(e.target.value)}
                disabled={busy !== ''}
              />
            </Field>
            <div className="notify-divider">oder ntfy</div>
            <Field label="ntfy-URL" htmlFor="set-ntfy-url" hint="z. B. https://ntfy.sh oder die URL deines eigenen ntfy-Servers.">
              <input
                id="set-ntfy-url"
                type="text"
                inputMode="url"
                placeholder="https://ntfy.sh"
                value={ntfyUrl}
                onChange={(e) => setNtfyUrl(e.target.value)}
                disabled={busy !== ''}
              />
            </Field>
            <Field label="ntfy-Topic" htmlFor="set-ntfy-topic" hint="Beliebiger Topic-Name, z. B. scrapewacht – auf dem Handy in der ntfy-App abonnieren.">
              <input
                id="set-ntfy-topic"
                type="text"
                placeholder="scrapewacht"
                value={ntfyTopic}
                onChange={(e) => setNtfyTopic(e.target.value)}
                disabled={busy !== ''}
              />
            </Field>
            <div className="form-actions">
              <button type="submit" className="btn btn-primary" disabled={busy !== ''}>
                {busy === 'n' ? <Spinner size={16} /> : <Icon name="save" size={16} />} Speichern
              </button>
              <button type="button" className="btn btn-ghost" onClick={testNotify} disabled={busy !== '' || !nConfigured}>
                {busy === 'n-test' ? <Spinner size={16} /> : <Icon name="bell" size={16} />} Testnachricht senden
              </button>
              {settings?.telegram_bot_token_set && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={clearTelegramToken} disabled={busy !== ''}>
                  Bot-Token entfernen
                </button>
              )}
            </div>
            {msg.notify && <Notice message={msg.notify.text} type={msg.notify.type} />}
          </form>
        </section>
      </div>

      <section className="card info-card">
        <h2><Icon name="info" size={18} /> Gut zu wissen</h2>
        <ul className="info-list">
          <li><strong>Speicherort:</strong> Schlüssel, Token und Chat-IDs liegen nur im Container in der SQLite-Datenbank – nicht im Repo, nicht in Logs. Die UI zeigt Secrets maskiert an.</li>
          <li><strong>Kein Login:</strong> ScrapeWacht ist für das LAN gedacht. Nicht direkt ins Internet stellen (sonst Reverse-Proxy mit Auth davorschalten).</li>
          <li><strong>Benachrichtigungen:</strong> Bei Änderungen (neu / geändert / entfernt) und fehlgeschlagenen Läufen schickt ScrapeWacht eine Nachricht; der Erstlauf eines Jobs meldet nichts. Pro Job lässt sich das im Job-Detail stummschalten. Leere Läufe (0 Einträge) speichern automatisch einen Diagnose-Screenshot.</li>
          <li><strong>API für Agenten:</strong> Alles geht auch per HTTP – Doku unter <a href="/docs" target="_blank" rel="noreferrer" className="text-link">/docs</a>. Schnellstart:
            <pre className="code-block">{`curl -X POST ${typeof window !== 'undefined' ? window.location.origin : ''}/api/quick \\
  -H 'Content-Type: application/json' \\
  -d '{"url":"https://beispiel.de","goal":"Alle Produkte und Preise"}'`}</pre>
          </li>
          <li><strong>Neuen Scraper anlegen:</strong> <Link to="/neu" className="text-link">/neu</Link> – Seite und Ziel in Klartext reichen.</li>
        </ul>
      </section>
    </>
  )
}

import React, { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api.js'
import { SCHEDULE_PRESETS, cronChoiceFor, describeCron, hostOf } from '../format.js'
import Icon from '../icons.jsx'
import { DataTable, ErrorBox, Field, Notice, Spinner } from '../ui.jsx'

const EXAMPLES = [
  'Alle Produktnamen und Preise auf dieser Seite',
  'Alle Artikelüberschriften, Links und Datumsangaben',
  'Alle Zeilen der Tabelle mit Name, Wert und Datum',
]

const STEPS = [
  { key: 'form', label: 'Seite & Ziel' },
  { key: 'preview', label: 'Plan prüfen' },
  { key: 'details', label: 'Zeitplan & Speichern' },
]

export default function NewJob({ settings }) {
  const navigate = useNavigate()
  const [step, setStep] = useState('form')
  const [url, setUrl] = useState('')
  const [goal, setGoal] = useState('')
  const [feedback, setFeedback] = useState('')
  const [preview, setPreview] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [planText, setPlanText] = useState('')
  const [planMsg, setPlanMsg] = useState(null)
  const [testingPlan, setTestingPlan] = useState(false)
  const [name, setName] = useState('')
  const [cronChoice, setCronChoice] = useState('')
  const [customCron, setCustomCron] = useState('')
  const [notify, setNotify] = useState(true)
  const [saving, setSaving] = useState(false)

  const configured = Boolean(settings?.browserless_configured && settings?.openrouter_configured)
  const stepIndex = STEPS.findIndex((s) => s.key === step)

  async function analyze(refine = false) {
    if (!configured) {
      setError('Zuerst Browserless und OpenRouter in den Einstellungen hinterlegen.')
      return
    }
    if (!url.trim()) {
      setError('Bitte eine URL angeben (mit http:// oder https://).')
      return
    }
    if (goal.trim().length < 3) {
      setError('Bitte beschreiben, welche Daten du von der Seite brauchst.')
      return
    }
    setLoading(true)
    setError('')
    try {
      const body = { url: url.trim(), goal: goal.trim() }
      if (refine && preview) {
        body.feedback = feedback.trim()
        body.previous_plan = preview.plan
      }
      const res = await api.preview(body)
      setPreview(res)
      setPlanText(JSON.stringify(res.plan, null, 2))
      setPlanMsg(null)
      setFeedback('')
      if (!name.trim()) setName(hostOf(url))
      setStep('preview')
    } catch (err) {
      setError(err.message || 'Analyse fehlgeschlagen.')
    } finally {
      setLoading(false)
    }
  }

  async function testPlan() {
    let plan
    try {
      plan = JSON.parse(planText)
    } catch {
      setPlanMsg({ type: 'error', text: 'Plan ist kein gültiges JSON.' })
      return
    }
    setTestingPlan(true)
    setPlanMsg(null)
    try {
      const res = await api.extract({ url: url.trim(), plan })
      setPreview((prev) => ({
        ...prev,
        plan: res.plan,
        items: res.items,
        item_count: res.item_count,
        total_found: res.total_found,
        warnings: res.warnings,
      }))
      setPlanText(JSON.stringify(res.plan, null, 2))
      setPlanMsg({ type: 'ok', text: `Plan funktioniert: ${res.item_count} Einträge extrahiert.` })
    } catch (err) {
      setPlanMsg({ type: 'error', text: err.message })
    } finally {
      setTestingPlan(false)
    }
  }

  async function goToDetails() {
    let parsed
    try {
      parsed = JSON.parse(planText)
    } catch {
      setPlanMsg({ type: 'error', text: 'Plan ist kein gültiges JSON – bitte korrigieren oder „Plan testen“ nutzen.' })
      return
    }
    if (JSON.stringify(parsed) === JSON.stringify(preview.plan)) {
      setStep('details')
      return
    }
    setTestingPlan(true)
    setPlanMsg(null)
    try {
      const res = await api.extract({ url: url.trim(), plan: parsed })
      setPreview((prev) => ({
        ...prev,
        plan: res.plan,
        items: res.items,
        item_count: res.item_count,
        total_found: res.total_found,
        warnings: res.warnings,
      }))
      setPlanText(JSON.stringify(res.plan, null, 2))
      setPlanMsg({ type: 'ok', text: `Plan übernommen: ${res.item_count} Einträge.` })
      setStep('details')
    } catch (err) {
      setPlanMsg({ type: 'error', text: err.message })
    } finally {
      setTestingPlan(false)
    }
  }

  async function save() {
    const cron = cronChoice === 'custom' ? customCron.trim() : cronChoice
    if (cronChoice === 'custom' && !cron) {
      setError('Bitte einen Cron-Ausdruck angeben oder „Manuell“ wählen.')
      return
    }
    setSaving(true)
    setError('')
    try {
      const job = await api.createJob({
        name: name.trim(),
        url: url.trim(),
        goal: goal.trim(),
        plan: preview.plan,
        cron,
        notify,
      })
      navigate(`/job/${job.id}`)
    } catch (err) {
      setError(err.message || 'Speichern fehlgeschlagen.')
    } finally {
      setSaving(false)
    }
  }

  const columns = preview?.plan?.fields?.map((f) => f.name) || []

  return (
    <>
      <Link to="/" className="back-link"><Icon name="arrowLeft" size={16} /> Übersicht</Link>
      <div className="page-head">
        <div>
          <h1>Neuer Scraper</h1>
          <p className="page-sub">In drei Schritten von der Webseite zu strukturierten Daten.</p>
        </div>
      </div>

      <ol className="stepper" aria-label="Fortschritt">
        {STEPS.map((s, i) => (
          <li key={s.key} className={`step ${i === stepIndex ? 'is-current' : ''} ${i < stepIndex ? 'is-done' : ''}`}>
            <span className="step-num">{i < stepIndex ? <Icon name="check" size={14} /> : i + 1}</span>
            <span className="step-label">{s.label}</span>
          </li>
        ))}
      </ol>

      {!configured && (
        <div className="alert alert-warn">
          <Icon name="alert" size={18} />
          <span className="alert-text">
            Browserless und OpenRouter müssen zuerst eingerichtet sein.{' '}
            <Link to="/einstellungen">Zu den Einstellungen →</Link>
          </span>
        </div>
      )}
      <ErrorBox message={error} />

      {step === 'form' && (
        <section className="card form-card">
          <Field label="URL der Webseite" htmlFor="new-url" hint="Die Seite wird in Browserless (Headless-Chromium) geladen, inklusive JavaScript.">
            <input
              id="new-url"
              type="url"
              inputMode="url"
              autoComplete="url"
              placeholder="https://beispiel-shop.de/produkte"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              disabled={loading}
            />
          </Field>
          <Field
            label="Was soll extrahiert werden?"
            htmlFor="new-goal"
            hint="Beschreibe die gewünschten Daten in Klartext – die KI wählt die CSS-Selektoren."
          >
            <textarea
              id="new-goal"
              rows={3}
              placeholder="z.B. Alle Produktnamen und Preise auf dieser Seite"
              value={goal}
              onChange={(e) => setGoal(e.target.value)}
              disabled={loading}
            />
          </Field>
          <div className="example-chips" aria-label="Beispiele">
            {EXAMPLES.map((ex) => (
              <button key={ex} type="button" className="chip-btn" onClick={() => setGoal(ex)} disabled={loading}>
                {ex}
              </button>
            ))}
          </div>
          <div className="form-actions">
            <button type="button" className="btn btn-primary btn-lg" onClick={() => analyze(false)} disabled={loading || !configured}>
              {loading ? <Spinner size={18} /> : <Icon name="sparkles" size={18} />}
              {loading ? 'KI analysiert die Seite …' : 'Seite analysieren'}
            </button>
            {loading && (
              <span className="hint inline-hint">Browserless lädt die Seite, OpenRouter erstellt den Plan – ca. 10–30 s.</span>
            )}
          </div>
        </section>
      )}

      {step === 'preview' && preview && (
        <>
          <section className="card result-card">
            <div className="result-head">
              <div>
                <h2><Icon name="sparkles" size={18} /> Extraktionsplan</h2>
                <p className="result-summary">{preview.summary || preview.plan?.summary || 'Plan erstellt.'}</p>
              </div>
              <div className="result-meta">
                <span className="chip chip-ok">{preview.item_count} Einträge</span>
                {preview.total_found !== preview.item_count && (
                  <span className="chip chip-neutral">{preview.total_found} gefunden</span>
                )}
                {preview.model && <span className="chip chip-neutral">{preview.model}</span>}
                {preview.attempts > 1 && <span className="chip chip-change">{preview.attempts} KI-Versuche</span>}
              </div>
            </div>

            {preview.warnings?.length > 0 && (
              <div className="alert alert-warn">
                <Icon name="alert" size={18} />
                <span className="alert-text">{preview.warnings.join(' ')}</span>
              </div>
            )}

            <div className="plan-fields">
              <div className="plan-field-title">Felder ({preview.plan.fields.length})</div>
              <div className="table-wrap">
                <table className="data-table compact">
                  <thead>
                    <tr><th>Name</th><th>Selektor</th><th>Attribut</th><th>Typ</th></tr>
                  </thead>
                  <tbody>
                    {preview.plan.fields.map((f) => (
                      <tr key={f.name}>
                        <td><strong>{f.name}</strong>{preview.plan.key_field === f.name ? ' ★' : ''}</td>
                        <td><code>{f.selector}</code></td>
                        <td>{f.attr}</td>
                        <td>{f.type}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="hint">
                Einträge: <code>{preview.plan.item_selector || '(ganze Seite)'}</code> · Schlüsselfeld: <code>{preview.plan.key_field}</code>
                {preview.plan.wait_ms > 0 && <> · Wartezeit: {preview.plan.wait_ms} ms</>}
                {preview.plan.wait_selector && <> · Warte auf: <code>{preview.plan.wait_selector}</code></>}
              </p>
            </div>

            <h3 className="section-title">Vorschau der Daten</h3>
            <DataTable items={preview.items.slice(0, 10)} columns={columns} emptyText="Keine Einträge extrahiert – bitte Plan anpassen oder KI mit Feedback erneut fragen." />
            {preview.items.length > 10 && <p className="hint">Zeige 10 von {preview.item_count} Einträgen.</p>}

            <div className="refine-row">
              <input
                id="new-feedback"
                type="text"
                placeholder="KI verbessern, z.B. „Preise fehlen“ oder „nur Produkte mit Preis“"
                value={feedback}
                onChange={(e) => setFeedback(e.target.value)}
                disabled={loading}
                aria-label="Feedback an die KI"
              />
              <button type="button" className="btn btn-ghost" onClick={() => analyze(true)} disabled={loading}>
                {loading ? <Spinner size={16} /> : <Icon name="sparkles" size={16} />}
                {loading ? 'Verbessere …' : 'KI verbessern'}
              </button>
            </div>

            <details className="plan-json">
              <summary>Plan bearbeiten (JSON)</summary>
              <textarea
                aria-label="Plan JSON"
                rows={12}
                value={planText}
                onChange={(e) => setPlanText(e.target.value)}
                spellCheck={false}
              />
              <div className="form-actions">
                <button type="button" className="btn btn-ghost btn-sm" onClick={testPlan} disabled={testingPlan}>
                  {testingPlan ? <Spinner size={15} /> : <Icon name="play" size={15} />} Plan testen
                </button>
              </div>
              {planMsg && <Notice message={planMsg.text} type={planMsg.type} />}
            </details>
          </section>

          <div className="wizard-actions">
            <button type="button" className="btn btn-ghost" onClick={() => setStep('form')} disabled={loading}>
              <Icon name="arrowLeft" size={16} /> Zurück
            </button>
            <button type="button" className="btn btn-primary" onClick={goToDetails} disabled={testingPlan || loading}>
              {testingPlan ? <Spinner size={16} /> : <Icon name="arrowRight" size={16} />}
              {testingPlan ? 'Prüfe Plan …' : 'Weiter zu Zeitplan'}
            </button>
          </div>
        </>
      )}

      {step === 'details' && preview && (
        <section className="card form-card">
          <Field label="Name des Scrapers" htmlFor="new-name">
            <input
              id="new-name"
              type="text"
              placeholder="z.B. Shop Preise"
              value={name}
              onChange={(e) => setName(e.target.value)}
              disabled={saving}
            />
          </Field>
          <Field label="Zeitplan" htmlFor="new-cron" hint={`Aktuell: ${describeCron(cronChoice === 'custom' ? customCron : cronChoice)} · Zeitzone Europe/Berlin`}>
            <select id="new-cron" value={cronChoice} onChange={(e) => setCronChoice(e.target.value)} disabled={saving}>
              {SCHEDULE_PRESETS.map((p) => (
                <option key={p.value} value={p.value}>{p.label}</option>
              ))}
              <option value="custom">Eigener Cron-Ausdruck …</option>
            </select>
          </Field>
          {cronChoice === 'custom' && (
            <Field label="Cron-Ausdruck (5 Felder)" htmlFor="new-cron-custom" hint="Minute Stunde Tag Monat Wochentag – z.B. „*/30 * * * *“ für alle 30 Minuten.">
              <input
                id="new-cron-custom"
                type="text"
                placeholder="0 */6 * * *"
                value={customCron}
                onChange={(e) => setCustomCron(e.target.value)}
                disabled={saving}
                spellCheck={false}
              />
            </Field>
          )}
          <label className="checkbox-row" htmlFor="new-notify">
            <input
              id="new-notify"
              type="checkbox"
              checked={notify}
              onChange={(e) => setNotify(e.target.checked)}
              disabled={saving}
            />
            <span>
              Bei Änderungen und Fehlern benachrichtigen
              <small>Telegram / ntfy – Kanäle in den Einstellungen hinterlegen. Ohne Kanäle passiert nichts.</small>
            </span>
          </label>
          <div className="plan-summary-box">
            <div><span className="muted">URL:</span> {url}</div>
            <div><span className="muted">Ziel:</span> {goal}</div>
            <div><span className="muted">Felder:</span> {preview.plan.fields.map((f) => f.name).join(', ')}</div>
            <div><span className="muted">Einträge in Vorschau:</span> {preview.item_count}</div>
          </div>
          <div className="form-actions">
            <button type="button" className="btn btn-ghost" onClick={() => setStep('preview')} disabled={saving}>
              <Icon name="arrowLeft" size={16} /> Zurück
            </button>
            <button type="button" className="btn btn-primary btn-lg" onClick={save} disabled={saving}>
              {saving ? <Spinner size={18} /> : <Icon name="save" size={18} />}
              {saving ? 'Speichert …' : 'Scraper speichern'}
            </button>
          </div>
        </section>
      )}
    </>
  )
}

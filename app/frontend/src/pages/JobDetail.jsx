import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../api.js'
import { describeCron, fmtDateTime, fmtDuration, fmtTime, fmtValue, timeAgo } from '../format.js'
import Icon from '../icons.jsx'
import { ConfirmDialog, DataTable, DiffChips, ErrorBox, Field, Notice, RunStatus, Spinner } from '../ui.jsx'

const TRIGGER_LABELS = { manual: 'manuell', schedule: 'Zeitplan', api: 'API' }

function DiffPanel({ run }) {
  const diff = run.diff
  if (!diff) return null
  if (diff.first_run) {
    return (
      <div className="diff-panel">
        <span className="chip chip-neutral">Erster Lauf · {diff.added_count} Einträge erfasst</span>
      </div>
    )
  }
  const hasChanges = diff.changed_count || diff.added_count || diff.removed_count
  const keyField = run.plan?.key_field || ''
  const keyOf = (row) => (keyField && row[keyField] !== undefined ? String(row[keyField]) : `#${Object.values(row)[0] ?? ''}`)
  return (
    <section className="diff-panel card">
      <div className="diff-head">
        <h3>Änderungen zum vorherigen Lauf</h3>
        <DiffChips diff={diff} />
      </div>
      {!hasChanges && (
        <p className="muted">Keine Änderungen – alle {diff.same_count} Einträge sind identisch zum vorherigen Lauf.</p>
      )}
      {diff.changed_count > 0 && (
        <div className="diff-block">
          <h4>Geändert ({diff.changed_count})</h4>
          <ul className="diff-list">
            {diff.changed.map((item, i) => (
              <li key={i}>
                <strong>{item.key}</strong>
                {Object.entries(item.fields).map(([field, ch]) => (
                  <span key={field} className="diff-field">
                    {' '}· {field}: <s>{fmtValue(ch.old)}</s> → <b>{fmtValue(ch.new)}</b>
                  </span>
                ))}
              </li>
            ))}
          </ul>
        </div>
      )}
      {diff.added_count > 0 && (
        <div className="diff-block">
          <h4>Neu ({diff.added_count})</h4>
          <ul className="diff-list">
            {diff.added.map((row, i) => (
              <li key={i}><span className="chip chip-add">+</span> {keyOf(row)}</li>
            ))}
          </ul>
        </div>
      )}
      {diff.removed_count > 0 && (
        <div className="diff-block">
          <h4>Entfernt ({diff.removed_count})</h4>
          <ul className="diff-list">
            {diff.removed.map((row, i) => (
              <li key={i}><span className="chip chip-remove">−</span> {keyOf(row)}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  )
}

export default function JobDetail({ settings }) {
  const { id } = useParams()
  const jobId = Number(id)
  const navigate = useNavigate()

  const [job, setJob] = useState(null)
  const [runs, setRuns] = useState([])
  const [selected, setSelected] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [search, setSearch] = useState('')

  const [planText, setPlanText] = useState('')
  const [planMsg, setPlanMsg] = useState(null)
  const [planBusy, setPlanBusy] = useState(false)

  const [aiGoal, setAiGoal] = useState('')
  const [aiFeedback, setAiFeedback] = useState('')
  const [aiBusy, setAiBusy] = useState(false)
  const [aiError, setAiError] = useState('')
  const [aiResult, setAiResult] = useState(null)

  const [confirmDelete, setConfirmDelete] = useState(false)
  const [deleting, setDeleting] = useState(false)

  const loadAll = useCallback(
    async (preferRunId = null) => {
      try {
        const [jobData, runList] = await Promise.all([api.job(jobId), api.runs(jobId)])
        setJob(jobData)
        setRuns(runList)
        setPlanText(JSON.stringify(jobData.plan, null, 2))
        setAiGoal((prev) => prev || jobData.goal || '')
        const targetId = preferRunId || jobData.last_run?.id || runList[0]?.id || null
        if (targetId) {
          const run = await api.run(targetId)
          setSelected(run)
        } else {
          setSelected(null)
        }
        setError('')
      } catch (err) {
        setError(err.message || 'Laden fehlgeschlagen.')
      } finally {
        setLoading(false)
      }
    },
    [jobId]
  )

  useEffect(() => {
    setLoading(true)
    setJob(null)
    setSelected(null)
    setRuns([])
    loadAll()
  }, [loadAll])

  async function selectRun(runId) {
    setError('')
    try {
      const run = await api.run(runId)
      setSelected(run)
    } catch (err) {
      setError(err.message || 'Lauf konnte nicht geladen werden.')
    }
  }

  async function runNow() {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const run = await api.runJob(jobId)
      await loadAll(run.id)
      if (run.status === 'ok') {
        setNotice(`Lauf #${run.id} abgeschlossen: ${run.item_count} Einträge in ${fmtDuration(run.duration_ms)}.`)
      } else {
        setError(`Lauf #${run.id} fehlgeschlagen: ${run.error}`)
      }
    } catch (err) {
      setError(err.message || 'Lauf fehlgeschlagen.')
    } finally {
      setBusy(false)
    }
  }

  async function toggleEnabled() {
    setError('')
    try {
      const updated = await api.updateJob(jobId, { enabled: !job.enabled })
      setJob((prev) => ({ ...prev, ...updated }))
      setNotice(updated.enabled ? 'Scraper aktiviert.' : 'Scraper pausiert – Zeitplan ist gestoppt.')
    } catch (err) {
      setError(err.message)
    }
  }

  async function toggleNotify() {
    setError('')
    try {
      const updated = await api.updateJob(jobId, { notify: !job.notify })
      setJob((prev) => ({ ...prev, ...updated }))
      setNotice(
        updated.notify
          ? 'Benachrichtigungen für diesen Scraper aktiviert.'
          : 'Benachrichtigungen für diesen Scraper stummgeschaltet.'
      )
    } catch (err) {
      setError(err.message)
    }
  }

  async function deleteJob() {
    setDeleting(true)
    try {
      await api.deleteJob(jobId)
      navigate('/')
    } catch (err) {
      setError(err.message)
      setDeleting(false)
      setConfirmDelete(false)
    }
  }

  function parsePlan() {
    try {
      return JSON.parse(planText)
    } catch {
      setPlanMsg({ type: 'error', text: 'Plan ist kein gültiges JSON.' })
      return null
    }
  }

  async function testPlan() {
    const plan = parsePlan()
    if (!plan) return
    setPlanBusy(true)
    setPlanMsg(null)
    try {
      const res = await api.extract({ url: job.url, plan })
      setPlanMsg({ type: 'ok', text: `Plan funktioniert: ${res.item_count} Einträge (${res.total_found} gefunden).` })
    } catch (err) {
      setPlanMsg({ type: 'error', text: err.message })
    } finally {
      setPlanBusy(false)
    }
  }

  async function savePlan() {
    const plan = parsePlan()
    if (!plan) return
    setPlanBusy(true)
    setPlanMsg(null)
    try {
      await api.updateJob(jobId, { plan })
      await loadAll(selected?.id)
      setPlanMsg({ type: 'ok', text: 'Plan gespeichert.' })
    } catch (err) {
      setPlanMsg({ type: 'error', text: err.message })
    } finally {
      setPlanBusy(false)
    }
  }

  async function regeneratePlan() {
    if (aiGoal.trim().length < 3) {
      setAiError('Bitte ein Ziel angeben (z.B. „Alle Produkte und Preise“).')
      return
    }
    setAiBusy(true)
    setAiError('')
    setAiResult(null)
    try {
      const res = await api.preview({
        url: job.url,
        goal: aiGoal.trim(),
        feedback: aiFeedback.trim(),
        previous_plan: job.plan,
      })
      setAiResult(res)
    } catch (err) {
      setAiError(err.message || 'KI-Analyse fehlgeschlagen.')
    } finally {
      setAiBusy(false)
    }
  }

  async function applyAiPlan() {
    if (!aiResult) return
    setPlanBusy(true)
    setPlanMsg(null)
    try {
      await api.updateJob(jobId, { plan: aiResult.plan, goal: aiGoal.trim() })
      await loadAll(selected?.id)
      setAiResult(null)
      setAiFeedback('')
      setPlanMsg({ type: 'ok', text: 'KI-Plan übernommen und gespeichert.' })
    } catch (err) {
      setPlanMsg({ type: 'error', text: err.message })
    } finally {
      setPlanBusy(false)
    }
  }

  const columns = useMemo(() => {
    const fromPlan = (selected?.plan?.fields || []).map((f) => f.name)
    const keys = new Set(fromPlan)
    for (const row of selected?.data || []) {
      for (const key of Object.keys(row)) keys.add(key)
    }
    return Array.from(keys)
  }, [selected])

  const filteredRows = useMemo(() => {
    const rows = selected?.data || []
    const q = search.trim().toLowerCase()
    if (!q) return rows
    return rows.filter((row) => JSON.stringify(row).toLowerCase().includes(q))
  }, [selected, search])

  if (loading && !job) {
    return (
      <>
        <Link to="/" className="back-link"><Icon name="arrowLeft" size={16} /> Übersicht</Link>
        <div className="loading-row"><Spinner size={20} /> <span>Lade Scraper …</span></div>
      </>
    )
  }

  if (!job) {
    return (
      <>
        <Link to="/" className="back-link"><Icon name="arrowLeft" size={16} /> Übersicht</Link>
        <ErrorBox message={error || 'Scraper nicht gefunden.'} onRetry={() => loadAll()} />
      </>
    )
  }

  const configured = Boolean(settings?.browserless_configured && settings?.openrouter_configured)
  const fieldCount = job.plan?.fields?.length || 0
  const hasData = selected?.status === 'ok' && (selected.data?.length || 0) > 0

  return (
    <>
      <Link to="/" className="back-link"><Icon name="arrowLeft" size={16} /> Übersicht</Link>

      <div className="page-head job-detail-head">
        <div className="job-detail-title">
          <h1>{job.name}</h1>
          <a className="job-url-link" href={job.url} target="_blank" rel="noreferrer">
            <Icon name="globe" size={14} /> <span>{job.url}</span> <Icon name="external" size={13} />
          </a>
        </div>
        <div className="head-actions">
          <button type="button" className="btn btn-primary" onClick={runNow} disabled={busy}>
            {busy ? <Spinner size={17} /> : <Icon name="play" size={17} />}
            {busy ? 'Holt Daten …' : 'Jetzt holen'}
          </button>
          <button type="button" className="btn btn-ghost" onClick={toggleEnabled} disabled={busy}>
            {job.enabled ? 'Pausieren' : 'Aktivieren'}
          </button>
          <button
            type="button"
            className="btn btn-ghost"
            onClick={toggleNotify}
            disabled={busy}
            title={job.notify ? 'Benachrichtigungen aktiv – klicken zum Stummschalten' : 'Stummgeschaltet – klicken zum Aktivieren'}
          >
            <Icon name="bell" size={17} /> {job.notify ? 'Meldet' : 'Stumm'}
          </button>
          <button
            type="button"
            className="btn btn-ghost icon-only"
            onClick={() => setConfirmDelete(true)}
            aria-label="Scraper löschen"
            title="Scraper löschen"
          >
            <Icon name="trash" size={17} />
          </button>
        </div>
      </div>

      <Notice message={notice} />
      <ErrorBox message={error} onRetry={() => loadAll(selected?.id)} />

      <section className="card detail-meta">
        <div className="meta-cell">
          <span className="meta-label"><Icon name="clock" size={14} /> Zeitplan</span>
          <span className="meta-value">{describeCron(job.cron)}{!job.enabled && ' · pausiert'}</span>
          {job.next_run && <span className="meta-sub">Nächster Lauf: {fmtDateTime(job.next_run)}</span>}
        </div>
        <div className="meta-cell">
          <span className="meta-label"><Icon name="refresh" size={14} /> Letzter Lauf</span>
          <span className="meta-value">
            {selected ? `${timeAgo(selected.finished_at || selected.started_at)} · ${selected.item_count ?? 0} Einträge` : 'noch keiner'}
          </span>
          {selected && <span className="meta-sub">#{selected.id} · {fmtDateTime(selected.finished_at || selected.started_at)}</span>}
        </div>
        <div className="meta-cell">
          <span className="meta-label"><Icon name="table" size={14} /> Felder</span>
          <span className="meta-value">{fieldCount} Felder</span>
          <span className="meta-sub">{job.plan?.fields?.map((f) => f.name).join(', ')}</span>
        </div>
        <div className="meta-cell">
          <span className="meta-label"><Icon name="sparkles" size={14} /> Ziel</span>
          <span className="meta-value meta-goal">{job.goal || '–'}</span>
          <span className="meta-sub">{job.plan?.summary || ''}</span>
        </div>
      </section>

      <div className="detail-grid">
        <div className="detail-main">
          {selected ? (
            <section className="card run-card">
              <div className="run-head">
                <div className="run-title">
                  <h2>Lauf #{selected.id}</h2>
                  <RunStatus status={selected.status} />
                </div>
                <div className="run-sub">
                  {fmtDateTime(selected.finished_at || selected.started_at)} · {TRIGGER_LABELS[selected.trigger] || selected.trigger}
                  {selected.duration_ms !== null && selected.duration_ms !== undefined && ` · ${fmtDuration(selected.duration_ms)}`}
                  {selected.item_count !== null && selected.item_count !== undefined && ` · ${selected.item_count} Einträge`}
                </div>
              </div>

              {selected.status === 'error' && <ErrorBox message={selected.error || 'Lauf fehlgeschlagen.'} />}

              {selected.warnings?.length > 0 && (
                <div className="run-warnings" role="status">
                  <strong>Hinweise</strong>
                  <ul>
                    {selected.warnings.map((warning, i) => (
                      <li key={i}>{warning}</li>
                    ))}
                  </ul>
                </div>
              )}

              {selected.has_screenshot && (
                <details className="screenshot-box">
                  <summary><Icon name="eye" size={15} /> Diagnose-Screenshot ansehen</summary>
                  <img
                    className="run-screenshot"
                    src={`/api/runs/${selected.id}/screenshot`}
                    alt={`Screenshot der Seite bei Lauf #${selected.id}`}
                    loading="lazy"
                  />
                </details>
              )}

              {selected.status === 'ok' && <DiffPanel run={selected} />}

              {hasData && (
                <>
                  <div className="data-toolbar">
                    <div className="search-box">
                      <Icon name="search" size={16} />
                      <input
                        type="search"
                        aria-label="Daten durchsuchen"
                        placeholder="In Daten suchen …"
                        value={search}
                        onChange={(e) => setSearch(e.target.value)}
                      />
                    </div>
                    <div className="export-actions">
                      <a className="btn btn-ghost btn-sm" href={api.exportUrl(selected.id, 'csv')} download>
                        <Icon name="download" size={15} /> CSV
                      </a>
                      <a className="btn btn-ghost btn-sm" href={api.exportUrl(selected.id, 'json')} download>
                        <Icon name="download" size={15} /> JSON
                      </a>
                    </div>
                  </div>
                  <p className="hint data-count">
                    {filteredRows.length === (selected.data?.length || 0)
                      ? `${selected.data.length} Einträge`
                      : `${filteredRows.length} von ${selected.data.length} Einträgen`}
                  </p>
                  <DataTable
                    items={filteredRows}
                    columns={columns}
                    emptyText={search ? 'Kein Eintrag passt zur Suche.' : 'Keine Daten in diesem Lauf.'}
                  />
                </>
              )}

              {selected.status === 'ok' && !hasData && (
                <p className="muted">Dieser Lauf hat keine Einträge geliefert. Plan prüfen oder erneut holen.</p>
              )}
            </section>
          ) : (
            <section className="card empty-state">
              <Icon name="table" size={36} />
              <h2>Noch keine Läufe</h2>
              <p className="muted">Klicke auf „Jetzt holen“, um die Seite über Browserless zu laden und die Daten zu speichern.</p>
              <button type="button" className="btn btn-primary" onClick={runNow} disabled={busy}>
                {busy ? <Spinner size={17} /> : <Icon name="play" size={17} />} Jetzt holen
              </button>
            </section>
          )}

          <details className="card collapsible">
            <summary><Icon name="edit" size={17} /> Extraktionsplan bearbeiten</summary>
            <p className="hint">
              {fieldCount} Felder · Einträge: <code>{job.plan?.item_selector || '(ganze Seite)'}</code> · Schlüsselfeld:{' '}
              <code>{job.plan?.key_field}</code>
            </p>
            <textarea
              className="code-area"
              aria-label="Extraktionsplan JSON"
              rows={14}
              value={planText}
              onChange={(e) => setPlanText(e.target.value)}
              spellCheck={false}
            />
            <div className="form-actions">
              <button type="button" className="btn btn-ghost btn-sm" onClick={testPlan} disabled={planBusy}>
                {planBusy ? <Spinner size={15} /> : <Icon name="play" size={15} />} Plan testen
              </button>
              <button type="button" className="btn btn-primary btn-sm" onClick={savePlan} disabled={planBusy}>
                <Icon name="save" size={15} /> Plan speichern
              </button>
            </div>
            {planMsg && <Notice message={planMsg.text} type={planMsg.type} />}
          </details>

          <details className="card collapsible">
            <summary><Icon name="sparkles" size={17} /> KI-Plan neu erzeugen</summary>
            {!configured && (
              <div className="alert alert-warn">
                <Icon name="alert" size={18} />
                <span className="alert-text">Dafür müssen Browserless und OpenRouter in den <Link to="/einstellungen">Einstellungen</Link> eingerichtet sein.</span>
              </div>
            )}
            <Field label="Ziel (Klartext)" htmlFor="ai-goal">
              <textarea
                id="ai-goal"
                rows={2}
                value={aiGoal}
                onChange={(e) => setAiGoal(e.target.value)}
                placeholder="z.B. Alle Produktnamen und Preise"
                disabled={aiBusy}
              />
            </Field>
            <Field label="Feedback an die KI (optional)" htmlFor="ai-feedback">
              <input
                id="ai-feedback"
                type="text"
                value={aiFeedback}
                onChange={(e) => setAiFeedback(e.target.value)}
                placeholder="z.B. Preise fehlen, nur Produkte mit Preis …"
                disabled={aiBusy}
              />
            </Field>
            <div className="form-actions">
              <button type="button" className="btn btn-ghost" onClick={regeneratePlan} disabled={aiBusy || !configured}>
                {aiBusy ? <Spinner size={16} /> : <Icon name="sparkles" size={16} />}
                {aiBusy ? 'KI analysiert …' : 'KI-Plan erzeugen'}
              </button>
            </div>
            {aiError && <ErrorBox message={aiError} />}
            {aiResult && (
              <div className="ai-result">
                <div className="result-head">
                  <div>
                    <h3>Vorschlag: {aiResult.summary || aiResult.plan?.summary}</h3>
                    <p className="hint">
                      {aiResult.item_count} Einträge · Modell {aiResult.model}
                      {aiResult.attempts > 1 && ` · ${aiResult.attempts} Versuche`}
                    </p>
                  </div>
                </div>
                {aiResult.warnings?.length > 0 && (
                  <div className="alert alert-warn">
                    <Icon name="alert" size={18} />
                    <span className="alert-text">{aiResult.warnings.join(' ')}</span>
                  </div>
                )}
                <DataTable
                  items={aiResult.items.slice(0, 10)}
                  columns={aiResult.plan.fields.map((f) => f.name)}
                  emptyText="Keine Einträge – Vorschlag ggf. verwerfen und mit Feedback erneut versuchen."
                />
                <div className="form-actions">
                  <button type="button" className="btn btn-primary btn-sm" onClick={applyAiPlan} disabled={planBusy}>
                    <Icon name="check" size={15} /> Als Plan übernehmen
                  </button>
                  <button type="button" className="btn btn-ghost btn-sm" onClick={() => setAiResult(null)} disabled={planBusy}>
                    Verwerfen
                  </button>
                </div>
              </div>
            )}
          </details>
        </div>

        <aside className="detail-side">
          <section className="card runs-panel">
            <h2><Icon name="clock" size={17} /> Läufe</h2>
            {runs.length === 0 && <p className="muted">Noch keine Läufe gespeichert.</p>}
            <ul className="runs-list">
              {runs.map((run) => (
                <li key={run.id}>
                  <button
                    type="button"
                    className={`run-item ${selected?.id === run.id ? 'is-active' : ''}`}
                    onClick={() => selectRun(run.id)}
                  >
                    <span className="run-item-top">
                      <span className={`dot dot-${run.status === 'ok' ? 'ok' : run.status === 'error' ? 'err' : 'run'}`} />
                      <strong>#{run.id}</strong>
                      <span className="run-item-time">{timeAgo(run.finished_at || run.started_at)}</span>
                      <span className="run-item-count">{run.status === 'ok' ? `${run.item_count ?? 0} Eintr.` : 'Fehler'}</span>
                    </span>
                    <span className="run-item-bottom">
                      <span className="muted">{fmtDateTime(run.started_at)}</span>
                      {run.status === 'ok' && run.diff && <DiffChips diff={run.diff} />}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </section>

          <section className="card api-card">
            <h2><Icon name="info" size={17} /> Als Schnittstelle</h2>
            <p className="hint">Diesen Scraper per HTTP auslösen (z. B. aus Codex, n8n oder einem Skript):</p>
            <pre className="code-block">{`curl -X POST \\
  ${typeof window !== 'undefined' ? window.location.origin : ''}/api/jobs/${job.id}/run`}</pre>
            <a href="/docs" target="_blank" rel="noreferrer" className="text-link">Vollständige API-Doku öffnen <Icon name="external" size={13} /></a>
          </section>
        </aside>
      </div>

      {confirmDelete && (
        <ConfirmDialog
          title="Scraper löschen?"
          message={`„${job.name}“ und alle ${runs.length} gespeicherten Läufe werden unwiderruflich gelöscht.`}
          confirmLabel="Endgültig löschen"
          busy={deleting}
          onConfirm={deleteJob}
          onCancel={() => setConfirmDelete(false)}
        />
      )}
    </>
  )
}

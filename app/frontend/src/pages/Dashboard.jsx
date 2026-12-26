import React, { useCallback, useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api.js'
import { describeCron, fmtDateTime, hostOf, timeAgo } from '../format.js'
import Icon from '../icons.jsx'
import { DiffChips, ErrorBox, RunStatus, Spinner } from '../ui.jsx'

function StatCard({ icon, label, value, sub }) {
  return (
    <div className="stat-card">
      <div className="stat-icon"><Icon name={icon} size={18} /></div>
      <div className="stat-body">
        <div className="stat-label">{label}</div>
        <div className="stat-value">{value}</div>
        {sub && <div className="stat-sub">{sub}</div>}
      </div>
    </div>
  )
}

export default function Dashboard() {
  const [jobs, setJobs] = useState(null)
  const [meta, setMeta] = useState(null)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [busyId, setBusyId] = useState(null)

  const load = useCallback(async () => {
    try {
      const [jobList, metaData] = await Promise.all([api.jobs(), api.meta()])
      setJobs(jobList)
      setMeta(metaData)
      setError('')
    } catch (err) {
      setError(err.message || 'Laden fehlgeschlagen.')
      setJobs((prev) => prev || [])
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  async function runNow(job) {
    setBusyId(job.id)
    setError('')
    try {
      const run = await api.runJob(job.id)
      if (run.status === 'error') {
        setError(`Lauf für „${job.name}“ fehlgeschlagen: ${run.error}`)
      }
      await load()
    } catch (err) {
      setError(err.message || 'Lauf fehlgeschlagen.')
    } finally {
      setBusyId(null)
    }
  }

  const filtered = useMemo(() => {
    const list = jobs || []
    const q = query.trim().toLowerCase()
    if (!q) return list
    return list.filter((job) => `${job.name} ${job.url}`.toLowerCase().includes(q))
  }, [jobs, query])

  const stats = meta?.stats
  const configured = meta?.settings?.browserless_configured && meta?.settings?.openrouter_configured
  const loading = jobs === null

  return (
    <>
      <div className="page-head">
        <div>
          <h1>Übersicht</h1>
          <p className="page-sub">Deine Scraper, Läufe und Preisänderungen auf einen Blick.</p>
        </div>
        <Link to="/neu" className="btn btn-primary">
          <Icon name="plus" size={18} /> Neuer Scraper
        </Link>
      </div>

      <ErrorBox message={error} onRetry={load} />

      {stats && (
        <div className="stats-grid">
          <StatCard icon="table" label="Scraper" value={stats.jobs} sub="angelegte Jobs" />
          <StatCard icon="refresh" label="Läufe" value={stats.runs} sub="insgesamt gespeichert" />
          <StatCard icon="alert" label="Fehler" value={stats.errors} sub="fehlgeschlagene Läufe" />
          <StatCard
            icon="clock"
            label="Zuletzt erfolgreich"
            value={stats.last_ok_at ? timeAgo(stats.last_ok_at) : '–'}
            sub={stats.last_ok_at ? fmtDateTime(stats.last_ok_at) : 'noch kein Lauf'}
          />
        </div>
      )}

      {loading && (
        <div className="loading-row"><Spinner size={20} /> <span>Lade Scraper …</span></div>
      )}

      {!loading && jobs.length === 0 && (
        <section className="card empty-state">
          <img src="/favicon.svg" alt="" width="56" height="56" />
          <h2>Noch keine Scraper angelegt</h2>
          <p className="muted">
            Seite auswählen, in Klartext sagen, was du brauchst – die KI baut die Selektoren, Browserless rendert die Seite
            und ein Cron-Zeitplan hält die Daten aktuell.
          </p>
          {meta && !configured && (
            <p className="hint">
              Schritt 1: <Link to="/einstellungen">Browserless-URL/Token und OpenRouter-Key hinterlegen</Link>.
            </p>
          )}
          <Link to="/neu" className="btn btn-primary btn-lg">
            <Icon name="sparkles" size={18} /> Ersten Scraper erstellen
          </Link>
        </section>
      )}

      {!loading && jobs.length > 0 && (
        <section className="jobs-section">
          {jobs.length > 3 && (
            <div className="search-row">
              <div className="search-box">
                <Icon name="search" size={16} />
                <input
                  type="search"
                  aria-label="Scraper filtern"
                  placeholder="Scraper filtern (Name oder URL) …"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
              </div>
            </div>
          )}
          {filtered.length === 0 && <p className="muted">Kein Scraper passt zu „{query}“.</p>}
          <div className="job-list">
            {filtered.map((job) => (
              <article className="job-card" key={job.id}>
                <div className="job-head">
                  <div className="job-title-wrap">
                    <Link to={`/job/${job.id}`} className="job-title">{job.name}</Link>
                    <div className="job-url">
                      <Icon name="globe" size={14} />
                      <span>{hostOf(job.url)}</span>
                    </div>
                  </div>
                  <div className="job-badges">
                    {!job.enabled && <span className="pill pill-muted">pausiert</span>}
                    <RunStatus status={job.last_run?.status} />
                  </div>
                </div>

                <div className="job-meta">
                  <span className="meta-item"><Icon name="clock" size={14} /> {describeCron(job.cron)}</span>
                  {job.last_run ? (
                    <span className="meta-item">
                      Zuletzt: {timeAgo(job.last_run.finished_at || job.last_run.started_at)} · {job.last_run.item_count ?? 0} Einträge
                    </span>
                  ) : (
                    <span className="meta-item">Noch kein Lauf</span>
                  )}
                  {job.next_run && <span className="meta-item">Nächster Lauf: {fmtDateTime(job.next_run)}</span>}
                </div>

                {job.last_run?.status === 'error' && job.last_run.error && (
                  <p className="job-error">{job.last_run.error}</p>
                )}

                <div className="job-foot">
                  <div className="job-diff">
                    <DiffChips diff={job.last_run?.diff} />
                  </div>
                  <div className="job-actions">
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => runNow(job)}
                      disabled={busyId === job.id}
                    >
                      {busyId === job.id ? <Spinner size={16} /> : <Icon name="play" size={16} />}
                      {busyId === job.id ? 'Holt …' : 'Jetzt holen'}
                    </button>
                    <Link to={`/job/${job.id}`} className="btn btn-primary btn-sm">
                      Details <Icon name="arrowRight" size={16} />
                    </Link>
                  </div>
                </div>
              </article>
            ))}
          </div>
        </section>
      )}
    </>
  )
}

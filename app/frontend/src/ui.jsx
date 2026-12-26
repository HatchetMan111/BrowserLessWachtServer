import React, { useEffect } from 'react'
import Icon from './icons.jsx'
import { fmtValue } from './format.js'

export function Spinner({ size = 18 }) {
  return (
    <svg className="icon spin" width={size} height={size} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="2.5" opacity="0.25" />
      <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" />
    </svg>
  )
}

export function ErrorBox({ message, onRetry }) {
  if (!message) return null
  return (
    <div className="alert alert-error" role="alert">
      <Icon name="alert" size={18} />
      <span className="alert-text">{message}</span>
      {onRetry && (
        <button type="button" className="btn btn-ghost btn-sm" onClick={onRetry}>
          <Icon name="refresh" size={15} /> Erneut versuchen
        </button>
      )}
    </div>
  )
}

export function Notice({ message, type = 'ok' }) {
  if (!message) return null
  return (
    <div className={`alert ${type === 'error' ? 'alert-error' : type === 'warn' ? 'alert-warn' : 'alert-ok'}`} role="status">
      <Icon name={type === 'ok' ? 'check' : 'alert'} size={18} />
      <span className="alert-text">{message}</span>
    </div>
  )
}

export function RunStatus({ status }) {
  if (!status) return <span className="pill pill-muted"><span className="dot" /> noch kein Lauf</span>
  const map = { ok: ['ok', 'OK'], error: ['err', 'Fehler'], running: ['run', 'läuft …'] }
  const [cls, label] = map[status] || ['muted', status]
  return <span className={`pill pill-${cls}`}><span className="dot" /> {label}</span>
}

export function DiffChips({ diff }) {
  if (!diff) return null
  if (diff.first_run) {
    return <span className="chip chip-neutral">{diff.added_count} Einträge erfasst</span>
  }
  const { added_count = 0, removed_count = 0, changed_count = 0, same_count = 0 } = diff
  if (!added_count && !removed_count && !changed_count) {
    return <span className="chip chip-ok"><Icon name="check" size={13} /> unverändert ({same_count})</span>
  }
  return (
    <span className="chips">
      {added_count > 0 && <span className="chip chip-add">+{added_count} neu</span>}
      {changed_count > 0 && <span className="chip chip-change">~{changed_count} geändert</span>}
      {removed_count > 0 && <span className="chip chip-remove">−{removed_count} entfernt</span>}
      {same_count > 0 && <span className="chip chip-neutral">{same_count} gleich</span>}
    </span>
  )
}

export function DataTable({ items, columns, emptyText = 'Keine Daten vorhanden.' }) {
  if (!items || items.length === 0) return <p className="muted table-empty">{emptyText}</p>
  const cols = columns && columns.length ? columns : Object.keys(items[0] || {})
  return (
    <div className="table-wrap" tabIndex={0}>
      <table className="data-table">
        <thead>
          <tr>
            {cols.map((col) => (
              <th key={col}>{col}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {items.map((row, index) => (
            <tr key={index}>
              {cols.map((col) => {
                const value = row[col]
                const isUrl = typeof value === 'string' && /^https?:\/\//.test(value)
                return (
                  <td key={col}>
                    {isUrl ? (
                      <a href={value} target="_blank" rel="noreferrer" className="table-link" title={value}>
                        {value.length > 46 ? `${value.slice(0, 46)}…` : value}
                      </a>
                    ) : (
                      fmtValue(value)
                    )}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function ConfirmDialog({ title, message, confirmLabel = 'Löschen', busy = false, onConfirm, onCancel }) {
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape' && !busy) onCancel?.()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [busy, onCancel])
  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget && !busy) onCancel?.()
      }}
    >
      <div className="modal-panel" role="dialog" aria-modal="true" aria-label={title}>
        <h2>{title}</h2>
        <p className="muted modal-text">{message}</p>
        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" onClick={onCancel} disabled={busy}>
            Abbrechen
          </button>
          <button type="button" className="btn btn-danger" onClick={onConfirm} disabled={busy}>
            {busy ? <Spinner size={16} /> : <Icon name="trash" size={16} />}
            {busy ? 'Bitte warten …' : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  )
}

export function Field({ label, hint, htmlFor, children }) {
  return (
    <div className="field">
      <label htmlFor={htmlFor}>{label}</label>
      {children}
      {hint && <p className="hint">{hint}</p>}
    </div>
  )
}

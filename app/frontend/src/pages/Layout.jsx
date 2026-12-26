import React from 'react'
import { NavLink, Outlet, useLocation } from 'react-router-dom'
import Icon from '../icons.jsx'

const NAV = [
  { to: '/', label: 'Übersicht', short: 'Übersicht', icon: 'grid', end: true },
  { to: '/neu', label: 'Neuer Scraper', short: 'Neu', icon: 'plus' },
  { to: '/einstellungen', label: 'Einstellungen', short: 'Einstellungen', icon: 'settings' },
]

function StatusRow({ ok, label, hint }) {
  return (
    <div className="status-row">
      <span className={`status-dot ${ok ? 'is-ok' : 'is-off'}`} aria-hidden="true" />
      <span className="status-label">{label}</span>
      <span className="status-hint">{ok ? (hint || 'bereit') : 'fehlt'}</span>
    </div>
  )
}

export default function Layout({ settings }) {
  const location = useLocation()
  const configured = Boolean(settings?.browserless_configured && settings?.openrouter_configured)
  const showBanner = settings && !configured && location.pathname !== '/einstellungen'

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <NavLink to="/" className="brand" aria-label="ScrapeWacht – zur Übersicht">
          <img src="/favicon.svg" alt="" width="42" height="42" />
          <span className="brand-text">
            <strong>ScrapeWacht</strong>
            <small>KI-Scraper mit Browserless</small>
          </span>
        </NavLink>

        <nav className="nav-desktop" aria-label="Hauptnavigation">
          {NAV.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) => `nav-link ${isActive ? 'is-active' : ''}`}
            >
              <Icon name={item.icon} size={19} />
              <span>{item.label}</span>
            </NavLink>
          ))}
        </nav>

        <div className="side-status">
          <div className="side-status-title">Dienste</div>
          <StatusRow ok={settings?.browserless_configured} label="Browserless" />
          <StatusRow ok={settings?.openrouter_configured} label="OpenRouter" hint={settings?.openrouter_model} />
          {settings?.version && <div className="side-version">v{settings.version} · LAN-Modus</div>}
        </div>
      </aside>

      <div className="app-main">
        <header className="mobile-topbar">
          <NavLink to="/" className="brand brand-small" aria-label="ScrapeWacht – zur Übersicht">
            <img src="/favicon.svg" alt="" width="30" height="30" />
            <strong>ScrapeWacht</strong>
          </NavLink>
          <span className={`status-dot ${configured ? 'is-ok' : 'is-off'}`} title={configured ? 'Dienste konfiguriert' : 'Dienste fehlen'} />
        </header>
        <main className="content">
          {showBanner && (
            <div className="alert alert-warn setup-banner">
              <Icon name="alert" size={18} />
              <span className="alert-text">
                Browserless und/oder OpenRouter sind noch nicht eingerichtet.{' '}
                <NavLink to="/einstellungen">Jetzt in den Einstellungen hinterlegen →</NavLink>
              </span>
            </div>
          )}
          <Outlet />
        </main>
      </div>

      <nav className="bottom-nav" aria-label="Navigation mobil">
        {NAV.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) => `bottom-link ${isActive ? 'is-active' : ''}`}
          >
            <Icon name={item.icon} size={22} />
            <span>{item.short}</span>
          </NavLink>
        ))}
      </nav>
    </div>
  )
}

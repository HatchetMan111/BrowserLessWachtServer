import React, { useCallback, useEffect, useState } from 'react'
import { Route, Routes, Navigate } from 'react-router-dom'
import { api } from './api.js'
import Layout from './pages/Layout.jsx'
import Dashboard from './pages/Dashboard.jsx'
import NewJob from './pages/NewJob.jsx'
import JobDetail from './pages/JobDetail.jsx'
import Settings from './pages/Settings.jsx'

export default function App() {
  const [settings, setSettings] = useState(null)

  const refreshSettings = useCallback(async () => {
    try {
      const data = await api.settings()
      setSettings(data)
      return data
    } catch {
      return null
    }
  }, [])

  useEffect(() => {
    refreshSettings()
  }, [refreshSettings])

  return (
    <Routes>
      <Route element={<Layout settings={settings} />}>
        <Route index element={<Dashboard />} />
        <Route path="neu" element={<NewJob settings={settings} refreshSettings={refreshSettings} />} />
        <Route path="job/:id" element={<JobDetail settings={settings} refreshSettings={refreshSettings} />} />
        <Route path="einstellungen" element={<Settings settings={settings} refreshSettings={refreshSettings} />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

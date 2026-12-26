export class ApiError extends Error {
  constructor(message, status = 0) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

function formatDetail(detail) {
  if (!detail) return ''
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        const field = Array.isArray(item?.loc) ? item.loc.filter((x) => x !== 'body').join('.') : ''
        const msg = item?.msg || ''
        return field ? `${field}: ${msg}` : msg
      })
      .join('; ')
  }
  if (typeof detail === 'object' && detail.message) return detail.message
  return ''
}

async function request(path, options = {}) {
  let resp
  try {
    resp = await fetch(path, options)
  } catch {
    throw new ApiError('Keine Verbindung zum Server. Läuft der Container bzw. besteht Netzwerk?', 0)
  }
  let data = null
  if (resp.status !== 204) {
    const contentType = resp.headers.get('content-type') || ''
    if (contentType.includes('application/json')) {
      try { data = await resp.json() } catch { data = null }
    } else {
      try {
        const text = await resp.text()
        data = text && text.length < 500 ? text : null
      } catch { data = null }
    }
  }
  if (!resp.ok) {
    const detail = data && typeof data === 'object' ? data.detail : data
    const message = formatDetail(detail) || `Fehler ${resp.status}`
    throw new ApiError(message, resp.status)
  }
  return data
}

function json(method, body) {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

export const api = {
  meta: () => request('/api/meta'),
  settings: () => request('/api/settings'),
  saveSettings: (data) => request('/api/settings', json('PUT', data)),
  testBrowserless: () => request('/api/settings/test/browserless', { method: 'POST' }),
  testOpenrouter: () => request('/api/settings/test/openrouter', { method: 'POST' }),
  testNotify: () => request('/api/settings/test/notify', { method: 'POST' }),
  models: (refresh = false) => request(`/api/models${refresh ? '?refresh=true' : ''}`),

  jobs: () => request('/api/jobs'),
  job: (id) => request(`/api/jobs/${id}`),
  createJob: (data) => request('/api/jobs', json('POST', data)),
  updateJob: (id, data) => request(`/api/jobs/${id}`, json('PATCH', data)),
  deleteJob: (id) => request(`/api/jobs/${id}`, { method: 'DELETE' }),
  runJob: (id) => request(`/api/jobs/${id}/run`, { method: 'POST' }),
  runs: (id) => request(`/api/jobs/${id}/runs`),
  run: (id) => request(`/api/runs/${id}`),

  preview: (data) => request('/api/preview', json('POST', data)),
  extract: (data) => request('/api/extract', json('POST', data)),

  exportUrl: (runId, format) => `/api/runs/${runId}/export?format=${format}`,
}

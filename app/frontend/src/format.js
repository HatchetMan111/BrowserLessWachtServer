export const SCHEDULE_PRESETS = [
  { value: '', label: 'Manuell – nur auf Knopfdruck' },
  { value: '0 * * * *', label: 'Stündlich' },
  { value: '0 */6 * * *', label: 'Alle 6 Stunden' },
  { value: '0 6 * * *', label: 'Täglich um 06:00' },
  { value: '0 6 * * 1', label: 'Wöchentlich (Montag 06:00)' },
]

const WEEKDAYS = ['Sonntag', 'Montag', 'Dienstag', 'Mittwoch', 'Donnerstag', 'Freitag', 'Samstag']

export function describeCron(cron) {
  const expr = (cron || '').trim()
  if (!expr) return 'Manuell'
  const preset = SCHEDULE_PRESETS.find((p) => p.value === expr)
  if (preset) return preset.label
  const parts = expr.split(/\s+/)
  if (parts.length !== 5) return `Cron: ${expr}`
  const [min, hour, dom, mon, dow] = parts
  const isNum = (v) => /^\d+$/.test(v)
  if (isNum(min) && isNum(hour) && dom === '*' && mon === '*') {
    const hh = String(Number(hour)).padStart(2, '0')
    const mm = String(Number(min)).padStart(2, '0')
    if (dow === '*') return `Täglich um ${hh}:${mm}`
    const day = Number(dow)
    if (day >= 0 && day <= 7) return `Wöchentlich (${WEEKDAYS[day % 7]} ${hh}:${mm})`
  }
  const everyHour = min.match(/^\*\/(\d+)$/)
  if (everyHour && hour === '*' && dom === '*' && mon === '*' && dow === '*') {
    const n = Number(everyHour[1])
    return n === 1 ? 'Stündlich' : `Alle ${n} Stunden`
  }
  const everyMin = min.match(/^\*\/(\d+)$/)
  if (everyMin && hour === '*' && dom === '*' && mon === '*' && dow === '*') {
    return `Alle ${everyMin[1]} Minuten`
  }
  if (min === '*' && hour === '*' && dom === '*' && mon === '*' && dow === '*') return 'Jede Minute'
  if (isNum(min) && hour === '*' && dom === '*' && mon === '*' && dow === '*') {
    return `Stündlich (Minute ${min})`
  }
  return `Cron: ${expr}`
}

export function cronChoiceFor(cron) {
  const expr = (cron || '').trim()
  if (!expr) return { choice: '', custom: '' }
  if (SCHEDULE_PRESETS.some((p) => p.value === expr)) return { choice: expr, custom: '' }
  return { choice: 'custom', custom: expr }
}

export function timeAgo(iso) {
  if (!iso) return '–'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '–'
  const diff = Date.now() - date.getTime()
  const abs = Math.abs(diff)
  const future = diff < 0
  const suffix = future ? 'in ' : 'vor '
  if (abs < 45 * 1000) return future ? 'gleich' : 'gerade eben'
  if (abs < 3600 * 1000) return `${suffix}${Math.round(abs / 60000)} Min.`
  if (abs < 86400 * 1000) return `${suffix}${Math.round(abs / 3600000)} Std.`
  if (abs < 7 * 86400 * 1000) return `${suffix}${Math.round(abs / 86400000)} Tg.`
  return date.toLocaleDateString('de-DE')
}

export function fmtDateTime(iso) {
  if (!iso) return '–'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '–'
  return date.toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit' })
}

export function fmtTime(iso) {
  if (!iso) return '–'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return '–'
  return date.toLocaleTimeString('de-DE', { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

export function fmtDuration(ms) {
  if (ms === null || ms === undefined) return '–'
  if (ms < 1000) return `${ms} ms`
  if (ms < 60000) return `${(ms / 1000).toFixed(1).replace('.', ',')} s`
  return `${Math.floor(ms / 60000)} min ${Math.round((ms % 60000) / 1000)} s`
}

export function fmtValue(value) {
  if (value === null || value === undefined || value === '') return '–'
  if (typeof value === 'number') {
    return Number.isInteger(value) ? value.toLocaleString('de-DE') : value.toLocaleString('de-DE', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  }
  return String(value)
}

export function statusLabel(status) {
  if (status === 'ok') return 'OK'
  if (status === 'error') return 'Fehler'
  if (status === 'running') return 'läuft …'
  return status || '–'
}

export function hostOf(url) {
  try {
    return new URL(url).host
  } catch {
    return url
  }
}

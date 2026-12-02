import L from 'leaflet'
import { useEffect, useRef, useState } from 'react'

export const SKILLS = [
  'first_aid', 'medical', 'search_rescue', 'swimming', 'driving', 'logistics',
  'cooking', 'construction', 'translation', 'counselling', 'communication',
]

export const label = (value) => {
  const text = String(value).replaceAll('_', ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}
export const options = (values) => values.map((value) => ({ value, label: label(value) }))
export const when = (iso) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })

// Status colour never stands alone: every badge also has an icon and its word.
const TONES = {
  critical: ['critical', '▲'], high: ['serious', '▲'], serious: ['serious', '▲'], moderate: ['warning', '!'],
  medium: ['warning', '!'], low: ['neutral', '•'], active: ['serious', '!'], contained: ['warning', '!'],
  open: ['warning', '○'], assigned: ['warning', '○'], in_progress: ['neutral', '◐'], accepted: ['good', '✓'],
  completed: ['good', '✓'], resolved: ['good', '✓'], verified: ['good', '✓'], pending: ['warning', '○'],
  cancelled: ['neutral', '✕'], declined: ['neutral', '✕'],
}

export function Badge({ value }) {
  const [tone, icon] = TONES[value] || ['neutral', '•']
  return (
    <span className={`badge ${tone}`}>
      <span aria-hidden="true">{icon}</span> {label(value)}
    </span>
  )
}

export const Notice = ({ error }) => (error ? <p className="notice error" role="alert">{error}</p> : null)
export const Empty = ({ children }) => <p className="empty">{children}</p>

export function Meter({ value, max, name }) {
  const ratio = max ? value / max : 0
  const tone = ratio >= 0.95 ? 'critical' : ratio >= 0.75 ? 'warning' : 'normal'
  return (
    <div className="meter-wrap">
      <div className="meter-label">
        <span>{name}</span>
        <span>{value} / {max}{tone === 'critical' ? ' · Full' : tone === 'warning' ? ' · Filling up' : ''}</span>
      </div>
      <div className={`meter ${tone}`} role="meter" aria-label={name} aria-valuenow={value} aria-valuemin={0} aria-valuemax={max}>
        <div style={{ width: `${Math.min(100, ratio * 100)}%` }} />
      </div>
    </div>
  )
}

export function ConfirmButton({ onConfirm, children, className = 'ghost' }) {
  const [armed, setArmed] = useState(false)
  useEffect(() => {
    if (!armed) return undefined
    const timer = setTimeout(() => setArmed(false), 4000)
    return () => clearTimeout(timer)
  }, [armed])
  return (
    <button type="button" className={armed ? 'danger' : className} onClick={() => (armed ? (setArmed(false), onConfirm()) : setArmed(true))}>
      {armed ? 'Click again to confirm' : children}
    </button>
  )
}

export const MARKERS = {
  incident: { color: '#4a3aa7', label: 'Incident' },
  request: { color: '#eb6834', label: 'Help request' },
  shelter: { color: '#2a78d6', label: 'Shelter' },
}

export const markersFor = (kind, items = [], text = (item) => item.title) =>
  items.map((item) => ({ kind, lat: item.lat, lng: item.lng, label: `${MARKERS[kind].label}: ${text(item)}` }))

export function MapView({ markers = [], picked, onPick, small }) {
  const node = useRef(null)
  const map = useRef(null)
  const layer = useRef(null)
  const fitted = useRef(false)
  const pick = useRef(onPick)
  pick.current = onPick
  const all = picked ? [...markers, { kind: 'request', ...picked, label: 'Selected location' }] : markers
  const signature = JSON.stringify(all)

  useEffect(() => {
    map.current = L.map(node.current, { scrollWheelZoom: false }).setView([20.6, 78.9], 4)
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; OpenStreetMap contributors',
    }).addTo(map.current)
    layer.current = L.layerGroup().addTo(map.current)
    map.current.on('click', (e) => {
      const point = e.latlng.wrap()
      pick.current?.(Number(point.lat.toFixed(5)), Number(point.lng.toFixed(5)))
    })
    return () => {
      map.current.remove()
      fitted.current = false
    }
  }, [])

  useEffect(() => {
    layer.current.clearLayers()
    const points = []
    for (const marker of JSON.parse(signature)) {
      if (marker.lat == null || marker.lng == null) continue
      // textContent, never HTML: labels contain text typed by users.
      const popup = document.createElement('span')
      popup.textContent = marker.label
      L.circleMarker([marker.lat, marker.lng], {
        radius: 9, color: '#fff', weight: 2, fillColor: MARKERS[marker.kind].color, fillOpacity: 1,
      }).bindPopup(popup).addTo(layer.current)
      points.push([marker.lat, marker.lng])
    }
    if (points.length && !fitted.current) {
      map.current.fitBounds(points, { padding: [30, 30], maxZoom: 13 })
      fitted.current = true
    } else if (picked && !map.current.getBounds().contains([picked.lat, picked.lng])) {
      map.current.setView([picked.lat, picked.lng], 13)
    }
  }, [signature])

  const kinds = [...new Set(markers.map((m) => m.kind))]
  return (
    <div>
      <div ref={node} className={small ? 'map small' : 'map'} aria-label="Map" />
      {kinds.length > 0 && (
        <ul className="legend">
          {kinds.map((kind) => (
            <li key={kind}><span style={{ background: MARKERS[kind].color }} /> {MARKERS[kind].label}</li>
          ))}
        </ul>
      )}
    </div>
  )
}

function LocationInput({ values, change }) {
  const [message, setMessage] = useState('')
  const locate = () => {
    if (!navigator.geolocation) return setMessage('This browser cannot share a location. Click the map instead.')
    setMessage('Finding you…')
    return navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        change({ lat: Number(coords.latitude.toFixed(5)), lng: Number(coords.longitude.toFixed(5)) })
        setMessage('')
      },
      () => setMessage('Could not get your location. Click the map instead.'),
    )
  }
  const picked = values.lat == null ? null : { lat: values.lat, lng: values.lng }
  return (
    <fieldset className="wide">
      <legend>Location</legend>
      <label>
        Area or address
        <input required maxLength={120} value={values.area} onChange={(e) => change({ area: e.target.value })} />
      </label>
      <div className="row">
        <button type="button" className="ghost" onClick={locate}>Use my location</button>
        <span className="muted">
          {picked ? `Pin set at ${picked.lat}, ${picked.lng}` : 'Optional: click the map to drop a pin'}
        </span>
        {picked && <button type="button" className="link" onClick={() => change({ lat: null, lng: null })}>Remove pin</button>}
      </div>
      {message && <p className="muted">{message}</p>}
      <MapView small picked={picked} onPick={(lat, lng) => change({ lat, lng })} />
    </fieldset>
  )
}

const blank = { checkbox: false, skills: [], number: '' }

function startingValues(fields, initial) {
  const values = {}
  for (const field of fields) {
    if (field.type === 'location') {
      values.area = initial?.area ?? ''
      values.lat = initial?.lat ?? null
      values.lng = initial?.lng ?? null
    } else {
      const fallback = field.default ?? (field.type === 'select' ? field.options[0].value : (blank[field.type] ?? ''))
      values[field.name] = initial?.[field.name] ?? fallback
    }
  }
  return values
}

/** One form for every screen, described by a list of fields. */
export function Form({ fields, initial, submitLabel, onSubmit, onCancel }) {
  const [values, setValues] = useState(() => startingValues(fields, initial))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const change = (patch) => setValues((current) => ({ ...current, ...patch }))

  const submit = async (event) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    const body = { ...values }
    for (const field of fields) {
      if (field.type === 'number') body[field.name] = Number(body[field.name])
      if (field.numeric) body[field.name] = body[field.name] === '' ? null : Number(body[field.name])
    }
    try {
      await onSubmit(body)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const control = (field) => {
    const { name, type = 'text', required = true } = field
    if (type === 'location') return <LocationInput key="location" values={values} change={change} />
    if (type === 'skills') {
      return (
        <fieldset key={name} className="wide">
          <legend>{field.label}</legend>
          <div className="checks">
            {SKILLS.map((skill) => (
              <label key={skill} className="check">
                <input
                  type="checkbox"
                  checked={values[name].includes(skill)}
                  onChange={(e) => change({ [name]: e.target.checked ? [...values[name], skill] : values[name].filter((s) => s !== skill) })}
                />
                {label(skill)}
              </label>
            ))}
          </div>
        </fieldset>
      )
    }
    if (type === 'checkbox') {
      return (
        <label key={name} className="check wide">
          <input type="checkbox" checked={values[name]} onChange={(e) => change({ [name]: e.target.checked })} />
          {field.label}
        </label>
      )
    }
    const shared = { value: values[name] ?? '', required, onChange: (e) => change({ [name]: e.target.value }) }
    return (
      <label key={name} className={type === 'textarea' ? 'wide' : undefined}>
        {field.label}
        {type === 'textarea' ? (
          <textarea {...shared} rows={3} maxLength={2000} />
        ) : type === 'select' ? (
          <select {...shared} required={false}>
            {field.options.map((option) => <option key={option.value} value={option.value}>{option.label}</option>)}
          </select>
        ) : (
          <input {...shared} type={type} min={field.min} max={field.max} minLength={field.minLength} autoComplete={field.autoComplete} />
        )}
      </label>
    )
  }

  return (
    <form className="form" onSubmit={submit}>
      {fields.map(control)}
      <div className="wide">
        <Notice error={error} />
        <div className="row">
          <button type="submit" disabled={busy}>{busy ? 'Saving…' : submitLabel}</button>
          {onCancel && <button type="button" className="ghost" onClick={onCancel}>Cancel</button>}
        </div>
      </div>
    </form>
  )
}

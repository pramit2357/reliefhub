import { useState } from 'react'
import { api, useAction, useData } from '../api.js'
import {
  Badge, ConfirmButton, Empty, Form, MapView, Meter, Notice, label, markersFor, options, when,
} from '../ui.jsx'

const SEVERITY = options(['low', 'moderate', 'high', 'critical'])
const persons = (n) => `${n} ${n === 1 ? 'person' : 'people'}`

function Stat({ name, value, note, href }) {
  return (
    <a className="stat" href={href}>
      <span className="stat-name">{name}</span>
      <span className="stat-value">{value}</span>
      <span className="muted">{note}</span>
    </a>
  )
}

export function Dashboard() {
  const stats = useData('/stats', 15000)
  const requests = useData('/requests', 15000)
  const incidents = useData('/incidents', 30000)
  const shelters = useData('/shelters', 30000)
  const s = stats.data
  const open = (requests.data || []).filter((r) => r.status === 'open')

  return (
    <>
      <h1>Command dashboard</h1>
      <Notice error={stats.error || requests.error} />
      {s && (
        <>
          <div className="stats">
            <Stat href="#/requests" name="Open help requests" value={s.open_requests} note={`${s.critical_requests} critical`} />
            <Stat href="#/tasks" name="Open tasks" value={s.open_tasks} note={`${s.unfilled_places} volunteer places unfilled`} />
            <Stat href="#/volunteers" name="Available volunteers" value={s.available_volunteers} note={`${s.pending_volunteers} awaiting verification`} />
            <Stat href="#/manage/incidents" name="Active incidents" value={s.active_incidents} note="Not yet resolved" />
            <Stat href="#/manage/resources" name="Low stock items" value={s.low_stock} note="At or below minimum" />
          </div>
          <div className="card">
            <Meter name="Total shelter occupancy" value={s.shelter_occupancy} max={s.shelter_capacity} />
          </div>
        </>
      )}

      <h2>Triage queue</h2>
      {requests.data && open.length === 0 && <Empty>No requests are waiting.</Empty>}
      <ul className="list">
        {open.slice(0, 5).map((r) => (
          <li key={r.id} className="card row between">
            <span><strong>{label(r.category)}</strong> · {r.area} · {persons(r.people)}</span>
            <span className="row">
              <Badge value={r.urgency} />
              <span className="muted">Priority {r.priority}</span>
              <a className="button" href="#/requests">Respond</a>
            </span>
          </li>
        ))}
      </ul>

      <h2>Situation map</h2>
      <MapView
        markers={[
          ...markersFor('incident', (incidents.data || []).filter((i) => i.status !== 'resolved')),
          ...markersFor('request', open, (r) => `${label(r.category)}, ${r.area}`),
          ...markersFor('shelter', shelters.data || [], (x) => x.name),
        ]}
      />
    </>
  )
}

function taskFields(incidents) {
  return [
    { name: 'title', label: 'Task title' },
    { name: 'needed', label: 'Volunteers needed', type: 'number', default: 2, min: 1, max: 500 },
    {
      name: 'incident_id', label: 'Incident', type: 'select', numeric: true,
      options: [{ value: '', label: 'None' }, ...incidents.filter((i) => i.status !== 'resolved').map((i) => ({ value: i.id, label: i.title }))],
    },
    { name: 'description', label: 'Instructions (visible to verified volunteers)', type: 'textarea', required: false },
    { name: 'skills', label: 'Skills required', type: 'skills' },
    { type: 'location' },
  ]
}

const SUGGESTED_SKILLS = {
  rescue: ['search_rescue', 'first_aid'], medical: ['medical', 'first_aid'], food: ['logistics'],
  water: ['logistics', 'driving'], shelter: ['logistics'], other: [],
}

export function Requests() {
  const { data, error, reload } = useData('/requests', 15000)
  const incidents = useData('/incidents')
  const [actionError, run] = useAction(reload)
  const [converting, setConverting] = useState(null)

  const setStatus = (r, status) => run(() => api(`/requests/${r.id}`, 'PATCH', { status }))

  return (
    <>
      <h1>Help requests</h1>
      <p className="muted">Waiting requests come first, ordered by priority (urgency, need, people, vulnerability and waiting time).</p>
      <Notice error={actionError || error} />
      {data?.length === 0 && <Empty>No requests yet.</Empty>}
      <ul className="list">
        {(data || []).map((r) => (
          <li key={r.id} className="card">
            <div className="row between">
              <h3>{label(r.category)} · {r.area}</h3>
              <span className="row">
                <Badge value={r.urgency} />
                <Badge value={r.status} />
              </span>
            </div>
            <p className="muted">
              Priority {r.priority} · {persons(r.people)}{r.vulnerable && ' · includes vulnerable people'} · {when(r.created_at)} · {r.code}
            </p>
            {r.description && <p>{r.description}</p>}
            <p>{r.name}: <a href={`tel:${r.phone}`}>{r.phone}</a></p>
            {converting === r.id ? (
              incidents.data && (
                <Form
                  fields={taskFields(incidents.data)}
                  initial={{
                    title: `${label(r.category)} support at ${r.area}`.slice(0, 120),
                    description: r.description,
                    skills: SUGGESTED_SKILLS[r.category],
                    area: r.area, lat: r.lat, lng: r.lng,
                  }}
                  submitLabel="Create task"
                  onCancel={() => setConverting(null)}
                  onSubmit={async (body) => {
                    await api('/tasks', 'POST', { ...body, request_id: r.id })
                    window.location.hash = '/tasks'
                  }}
                />
              )
            ) : (
              <div className="row">
                {r.status === 'open' && <button type="button" onClick={() => setConverting(r.id)}>Create task</button>}
                {['open', 'in_progress'].includes(r.status) ? (
                  <>
                    <button type="button" className="ghost" onClick={() => setStatus(r, 'resolved')}>Mark resolved</button>
                    <ConfirmButton onConfirm={() => setStatus(r, 'cancelled')}>Cancel request</ConfirmButton>
                  </>
                ) : (
                  <button type="button" className="ghost" onClick={() => setStatus(r, 'open')}>Reopen</button>
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
    </>
  )
}

function Suggestions({ task, run }) {
  const { data, error } = useData(`/tasks/${task.id}/matches`)
  if (!data) return error ? <Notice error={error} /> : <p>Ranking volunteers…</p>
  if (data.length === 0) return <Empty>No other verified, available volunteers.</Empty>
  return (
    <ul className="list tight">
      {data.map((v) => (
        <li key={v.user_id} className="row between">
          <span>
            <strong>{v.name}</strong> · {v.score}%
            <span className="muted">
              {' '}· {v.area}
              {v.distance_km != null && ` · ${v.distance_km} km`}
              {v.matched_skills.length > 0 && ` · ${v.matched_skills.map(label).join(', ')}`}
              {v.workload > 0 && ` · ${v.workload} active`}
            </span>
          </span>
          <button type="button" className="ghost" onClick={() => run(() => api(`/tasks/${task.id}/assign`, 'POST', { user_id: v.user_id }))}>
            Assign
          </button>
        </li>
      ))}
    </ul>
  )
}

export function Tasks() {
  const { data, error, reload } = useData('/tasks', 15000)
  const incidents = useData('/incidents')
  const [actionError, run] = useAction(reload)
  const [creating, setCreating] = useState(false)
  const [suggesting, setSuggesting] = useState(null)

  return (
    <>
      <div className="row between">
        <h1>Tasks</h1>
        {!creating && <button type="button" onClick={() => setCreating(true)}>New task</button>}
      </div>
      <Notice error={actionError || error} />
      {creating && incidents.data && (
        <div className="card">
          <Form
            fields={taskFields(incidents.data)}
            submitLabel="Create task"
            onCancel={() => setCreating(false)}
            onSubmit={async (body) => {
              await api('/tasks', 'POST', body)
              setCreating(false)
              reload()
            }}
          />
        </div>
      )}
      {data?.length === 0 && <Empty>No tasks yet.</Empty>}
      <ul className="list">
        {(data || []).map((task) => (
          <li key={task.id} className="card">
            <div className="row between">
              <h3>{task.title}</h3>
              <Badge value={task.status} />
            </div>
            <p className="muted">
              {task.area}{task.incident && ` · ${task.incident}`}
              {task.skills.length > 0 && ` · needs ${task.skills.map(label).join(', ')}`}
              {task.contact && ` · for ${task.contact.name} (${task.contact.phone})`}
            </p>
            {task.description && <p>{task.description}</p>}
            <Meter name="Volunteers" value={task.filled} max={task.needed} />
            {task.assignments.length > 0 && (
              <ul className="list tight">
                {task.assignments.map((a) => (
                  <li key={a.id} className="row between">
                    <span>{a.name} · <a href={`tel:${a.phone}`}>{a.phone}</a></span>
                    <span className="row">
                      <Badge value={a.status} />
                      {task.status === 'open' && ['assigned', 'accepted'].includes(a.status) && (
                        <ConfirmButton onConfirm={() => run(() => api(`/assignments/${a.id}`, 'PATCH', { status: 'declined' }))}>Remove</ConfirmButton>
                      )}
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {task.status === 'open' && (
              <div className="row">
                {task.filled < task.needed && (
                  <button type="button" onClick={() => setSuggesting(suggesting === task.id ? null : task.id)}>
                    {suggesting === task.id ? 'Hide suggestions' : 'Suggest volunteers'}
                  </button>
                )}
                <button type="button" className="ghost" onClick={() => run(() => api(`/tasks/${task.id}`, 'PATCH', { status: 'completed' }))}>
                  Mark completed
                </button>
                <ConfirmButton onConfirm={() => run(() => api(`/tasks/${task.id}`, 'PATCH', { status: 'cancelled' }))}>Cancel task</ConfirmButton>
              </div>
            )}
            {suggesting === task.id && task.status === 'open' && task.filled < task.needed && (
              // Keyed on the assignments so the ranking reloads after each assign.
              <Suggestions key={task.assignments.length} task={task} run={run} />
            )}
          </li>
        ))}
      </ul>
    </>
  )
}

export function Volunteers() {
  const { data, error, reload } = useData('/volunteers', 20000)
  const [actionError, run] = useAction(reload)
  const verify = (v, verified) => run(() => api(`/volunteers/${v.id}`, 'PATCH', { verified }))
  return (
    <>
      <h1>Volunteers</h1>
      <p className="muted">Confirm a volunteer&apos;s identity before verifying: verified volunteers can join tasks and see requester contacts.</p>
      <Notice error={actionError || error} />
      {data?.length === 0 && <Empty>No volunteers have signed up yet.</Empty>}
      <ul className="list">
        {(data || []).map((v) => (
          <li key={v.id} className="card">
            <div className="row between">
              <h3>{v.name}</h3>
              <span className="row">
                <Badge value={v.verified ? 'verified' : 'pending'} />
                {!v.available && <span className="badge neutral">Unavailable</span>}
              </span>
            </div>
            <p className="muted">{v.area} · {v.email} · <a href={`tel:${v.phone}`}>{v.phone}</a></p>
            <p className="chips">{v.skills.map((s) => <span key={s} className="chip">{label(s)}</span>)}</p>
            <div className="row between">
              <span className="muted">{v.active} active · {v.completed} completed</span>
              {v.verified
                ? <ConfirmButton onConfirm={() => verify(v, false)}>Revoke verification</ConfirmButton>
                : <button type="button" onClick={() => verify(v, true)}>Verify</button>}
            </div>
          </li>
        ))}
      </ul>
    </>
  )
}

// Incidents, shelters, resources and alerts share one screen: only their fields and summary differ.
const KINDS = {
  incidents: {
    title: 'Incidents',
    name: (x) => x.title,
    fields: [
      { name: 'title', label: 'Title' },
      { name: 'kind', label: 'Type', type: 'select', options: options(['flood', 'earthquake', 'fire', 'cyclone', 'landslide', 'other']) },
      { name: 'severity', label: 'Severity', type: 'select', options: SEVERITY },
      { name: 'status', label: 'Status', type: 'select', options: options(['active', 'contained', 'resolved']) },
      { name: 'description', label: 'Description', type: 'textarea', required: false },
      { type: 'location' },
    ],
    summary: (x) => (
      <>
        <p className="row"><Badge value={x.severity} /><Badge value={x.status} /></p>
        <p className="muted">{label(x.kind)} · {x.area} · {when(x.created_at)}</p>
        <p>{x.description}</p>
      </>
    ),
  },
  shelters: {
    title: 'Shelters',
    name: (x) => x.name,
    fields: [
      { name: 'name', label: 'Name' },
      { name: 'capacity', label: 'Capacity', type: 'number', min: 0 },
      { name: 'occupancy', label: 'Current occupancy', type: 'number', default: 0, min: 0 },
      { name: 'contact', label: 'Contact number', type: 'tel', required: false },
      { type: 'location' },
    ],
    summary: (x) => (
      <>
        <p className="muted">{x.area}{x.contact && ` · ${x.contact}`}</p>
        <Meter name="Occupancy" value={x.occupancy} max={x.capacity} />
      </>
    ),
  },
  resources: {
    title: 'Resources',
    name: (x) => x.name,
    fields: [
      { name: 'name', label: 'Item' },
      { name: 'category', label: 'Category', type: 'select', options: options(['food', 'water', 'medical', 'shelter', 'equipment', 'other']) },
      { name: 'quantity', label: 'Quantity in stock', type: 'number', min: 0 },
      { name: 'unit', label: 'Unit (kits, litres…)' },
      { name: 'location', label: 'Stored at' },
      { name: 'minimum', label: 'Warn when stock is at or below', type: 'number', default: 0, min: 0 },
    ],
    summary: (x) => (
      <>
        <p className="muted">{label(x.category)} · {x.location}</p>
        <p>
          <span className="stat-value">{x.quantity}</span> {x.unit}{' '}
          {x.quantity <= x.minimum && <span className="badge critical">▲ Low stock</span>}
        </p>
      </>
    ),
  },
  alerts: {
    title: 'Alerts',
    name: (x) => x.title,
    fields: [
      { name: 'title', label: 'Headline' },
      { name: 'severity', label: 'Severity', type: 'select', options: SEVERITY },
      { name: 'area', label: 'Area affected' },
      { name: 'message', label: 'Message to the public', type: 'textarea' },
      { name: 'active', label: 'Show on the public home page', type: 'checkbox', default: true },
    ],
    summary: (x) => (
      <>
        <p className="row"><Badge value={x.severity} /><span className="badge neutral">{x.active ? 'Published' : 'Hidden'}</span></p>
        <p className="muted">{x.area} · {when(x.created_at)}</p>
        <p>{x.message}</p>
      </>
    ),
  },
}

function Dispatch({ item, run }) {
  const [amount, setAmount] = useState('')
  const move = (sign) => {
    const n = Math.floor(Number(amount))
    if (n > 0) run(() => api(`/resources/${item.id}/adjust`, 'POST', { delta: sign * n })).then(() => setAmount(''))
  }
  return (
    <div className="row">
      <input className="amount" type="number" min="1" aria-label={`Amount of ${item.name}`} placeholder="Amount" value={amount} onChange={(e) => setAmount(e.target.value)} />
      <button type="button" onClick={() => move(-1)}>Dispatch</button>
      <button type="button" className="ghost" onClick={() => move(1)}>Restock</button>
    </div>
  )
}

export function Manage({ kind }) {
  const config = KINDS[kind]
  const { data, error, reload } = useData(`/${kind}`, 30000)
  const [actionError, run] = useAction(reload)
  const [editing, setEditing] = useState(null) // null, 'new', or the item

  if (!config) return <p>Page not found.</p>

  const save = async (body) => {
    await api(editing === 'new' ? `/${kind}` : `/${kind}/${editing.id}`, editing === 'new' ? 'POST' : 'PUT', body)
    setEditing(null)
    reload()
  }

  return (
    <>
      <div className="row between">
        <h1>{config.title}</h1>
        {!editing && <button type="button" onClick={() => setEditing('new')}>Add new</button>}
      </div>
      <Notice error={actionError || error} />
      {editing && (
        <div className="card">
          <h2>{editing === 'new' ? 'Add' : `Edit ${config.name(editing)}`}</h2>
          <Form
            key={editing === 'new' ? 'new' : editing.id}
            fields={config.fields}
            initial={editing === 'new' ? undefined : editing}
            submitLabel="Save"
            onCancel={() => setEditing(null)}
            onSubmit={save}
          />
        </div>
      )}
      {data?.length === 0 && <Empty>Nothing here yet.</Empty>}
      <div className="grid">
        {(data || []).map((item) => (
          <article key={item.id} className="card">
            <h3>{config.name(item)}</h3>
            {config.summary(item)}
            {kind === 'resources' && <Dispatch item={item} run={run} />}
            <div className="row">
              <button type="button" className="ghost" onClick={() => { setEditing(item); window.scrollTo(0, 0) }}>Edit</button>
              <ConfirmButton onConfirm={() => run(() => api(`/${kind}/${item.id}`, 'DELETE'))}>Delete</ConfirmButton>
            </div>
          </article>
        ))}
      </div>
    </>
  )
}

export const Alerts = () => <Manage key="alerts" kind="alerts" />

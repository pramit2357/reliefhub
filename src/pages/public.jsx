import { useState } from 'react'
import { api, useData } from '../api.js'
import { Badge, Empty, Form, MapView, Meter, Notice, label, markersFor, options, when } from '../ui.jsx'

export function Home({ user }) {
  const alerts = useData('/alerts', 30000)
  const incidents = useData('/incidents', 30000)
  const shelters = useData('/shelters', 30000)
  const rank = ['critical', 'high', 'moderate', 'low']
  const live = (alerts.data || []).filter((a) => a.active).sort((a, b) => rank.indexOf(a.severity) - rank.indexOf(b.severity))
  const ongoing = (incidents.data || []).filter((i) => i.status !== 'resolved')

  return (
    <>
      <section className="hero">
        <h1>Disaster response, coordinated</h1>
        <p>Ask for help, find a shelter, or join the volunteers responding near you.</p>
        <div className="row">
          <a className="button urgent" href="#/help">Request help</a>
          {!user && <a className="button" href="#/register">Become a volunteer</a>}
          <a className="button ghost" href="#/shelters">Find a shelter</a>
        </div>
      </section>

      <Notice error={alerts.error || incidents.error || shelters.error} />

      {live.map((alert) => (
        <article key={alert.id} className={`alert ${alert.severity}`}>
          <div className="row between">
            <h3>{alert.title}</h3>
            <Badge value={alert.severity} />
          </div>
          <p>{alert.message}</p>
          <p className="muted">{alert.area} · {when(alert.created_at)}</p>
        </article>
      ))}

      <h2>Situation map</h2>
      <MapView markers={[...markersFor('incident', ongoing), ...markersFor('shelter', shelters.data || [], (s) => s.name)]} />

      <h2>Ongoing incidents</h2>
      {ongoing.length === 0 && <Empty>No ongoing incidents.</Empty>}
      <div className="grid">
        {ongoing.map((incident) => (
          <article key={incident.id} className="card">
            <div className="row">
              <Badge value={incident.severity} />
              <Badge value={incident.status} />
            </div>
            <h3>{incident.title}</h3>
            <p className="muted">{label(incident.kind)} · {incident.area}</p>
            <p>{incident.description}</p>
          </article>
        ))}
      </div>
    </>
  )
}

const HELP_FIELDS = [
  { name: 'name', label: 'Your name' },
  { name: 'phone', label: 'Phone number', type: 'tel' },
  { name: 'category', label: 'What do you need?', type: 'select', options: options(['rescue', 'medical', 'food', 'water', 'shelter', 'other']) },
  { name: 'urgency', label: 'How urgent is it?', type: 'select', default: 'high', options: options(['low', 'medium', 'high', 'critical']) },
  { name: 'people', label: 'Number of people', type: 'number', default: 1, min: 1, max: 10000 },
  { name: 'vulnerable', label: 'Includes children, elderly, pregnant or disabled people', type: 'checkbox' },
  { name: 'description', label: 'What is happening?', type: 'textarea', required: false },
  { type: 'location' },
]

export function RequestHelp() {
  const [sent, setSent] = useState(null)
  if (sent) {
    return (
      <section className="card narrow">
        <h1>Request received</h1>
        <p>Save this code to check progress:</p>
        <p className="code">{sent}</p>
        <div className="row">
          <a className="button" href={`#/track/${sent}`}>Track this request</a>
          <button type="button" className="ghost" onClick={() => setSent(null)}>Send another</button>
        </div>
      </section>
    )
  }
  return (
    <>
      <h1>Request help</h1>
      <p className="notice warning">
        <strong>If a life is in immediate danger, call emergency services first (112 in India).</strong> No account is needed.
        Your name and phone are shown only to coordinators and the volunteers handling your request.
      </p>
      <Form fields={HELP_FIELDS} submitLabel="Send request" onSubmit={async (body) => setSent((await api('/requests', 'POST', body)).code)} />
    </>
  )
}

export function Track({ code }) {
  const [text, setText] = useState(code || '')
  return (
    <section className="narrow">
      <h1>Track a request</h1>
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault()
          window.location.hash = `/track/${encodeURIComponent(text.trim())}`
        }}
      >
        <input aria-label="Tracking code" placeholder="Tracking code" required value={text} onChange={(e) => setText(e.target.value)} />
        <button type="submit">Check</button>
      </form>
      {code && <TrackResult code={code} />}
    </section>
  )
}

const MEANING = {
  open: 'Received. Waiting for a coordinator to assign it.',
  in_progress: 'A response task has been created for this request.',
  resolved: 'Marked as resolved.',
  cancelled: 'This request was closed without action.',
}

function TrackResult({ code }) {
  const { data, error } = useData(`/requests/track/${code}`, 15000)
  if (error) return <Notice error={error} />
  if (!data) return <p>Checking…</p>
  return (
    <article className="card">
      <Badge value={data.status} />
      <h3>{label(data.category)} request {data.code}</h3>
      <p>{MEANING[data.status]}</p>
      <p className="muted">Sent {when(data.created_at)}</p>
    </article>
  )
}

export function Shelters() {
  const { data, error } = useData('/shelters', 30000)
  return (
    <>
      <h1>Shelters</h1>
      <Notice error={error} />
      <MapView markers={markersFor('shelter', data || [], (s) => s.name)} />
      {data?.length === 0 && <Empty>No shelters are listed yet.</Empty>}
      <div className="grid">
        {(data || []).map((shelter) => (
          <article key={shelter.id} className="card">
            <h3>{shelter.name}</h3>
            <p className="muted">{shelter.area}</p>
            <Meter name="Occupancy" value={shelter.occupancy} max={shelter.capacity} />
            {shelter.contact && <p>Contact: <a href={`tel:${shelter.contact}`}>{shelter.contact}</a></p>}
          </article>
        ))}
      </div>
    </>
  )
}

export function SignIn({ onSignIn }) {
  const fields = [
    { name: 'email', label: 'Email', type: 'email', autoComplete: 'username' },
    { name: 'password', label: 'Password', type: 'password', autoComplete: 'current-password' },
  ]
  return (
    <section className="narrow">
      <h1>Sign in</h1>
      <Form fields={fields} submitLabel="Sign in" onSubmit={async (body) => onSignIn(await api('/auth/login', 'POST', body))} />
      <p>New volunteer? <a href="#/register">Create an account</a></p>
    </section>
  )
}

export const PROFILE_FIELDS = [
  { name: 'name', label: 'Full name' },
  { name: 'phone', label: 'Phone number', type: 'tel' },
  { name: 'skills', label: 'Skills', type: 'skills' },
  { name: 'available', label: 'I am available to be assigned', type: 'checkbox', default: true },
  { type: 'location' },
]

export function SignUp({ onSignIn }) {
  const fields = [
    { name: 'email', label: 'Email', type: 'email', autoComplete: 'username' },
    { name: 'password', label: 'Password (8 characters or more)', type: 'password', minLength: 8, autoComplete: 'new-password' },
    ...PROFILE_FIELDS,
  ]
  return (
    <>
      <h1>Volunteer sign-up</h1>
      <p>A coordinator verifies new volunteers before they can see or join tasks.</p>
      <Form fields={fields} submitLabel="Create account" onSubmit={async (body) => onSignIn(await api('/auth/register', 'POST', body))} />
    </>
  )
}

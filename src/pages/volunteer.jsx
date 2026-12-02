import { useState } from 'react'
import { api, useAction, useData } from '../api.js'
import { Badge, ConfirmButton, Empty, Form, Meter, Notice, label } from '../ui.jsx'
import { PROFILE_FIELDS } from './public.jsx'

export function MyTasks({ user, refreshUser }) {
  if (!user.verified) {
    return (
      <section className="card narrow">
        <h1>Waiting for verification</h1>
        <p>A coordinator needs to verify your account before you can see tasks. Meanwhile, keep your profile up to date.</p>
        <div className="row">
          <button type="button" onClick={refreshUser}>Check again</button>
          <a className="button ghost" href="#/profile">Edit profile</a>
        </div>
      </section>
    )
  }
  return <TaskBoard />
}

function TaskBoard() {
  const { data, error, reload } = useData('/tasks', 15000)
  const [actionError, run] = useAction(reload)
  if (!data) return error ? <Notice error={error} /> : <p>Loading…</p>

  const status = (task) => task.mine?.status
  const live = data.filter((t) => t.status === 'open' && ['assigned', 'accepted'].includes(status(t)))
  const open = data.filter((t) => t.status === 'open' && !t.mine)
  const past = data.filter((t) => status(t) === 'completed' || (t.mine && t.status !== 'open'))

  const set = (task, next) => run(() => api(`/assignments/${task.mine.id}`, 'PATCH', { status: next }))

  const actions = (task) => {
    if (status(task) === 'assigned') {
      return (
        <>
          <button type="button" onClick={() => set(task, 'accepted')}>Accept</button>
          <button type="button" className="ghost" onClick={() => set(task, 'declined')}>Decline</button>
        </>
      )
    }
    if (status(task) === 'accepted') {
      return (
        <>
          <button type="button" onClick={() => set(task, 'completed')}>Mark my part done</button>
          <ConfirmButton onConfirm={() => set(task, 'declined')}>Withdraw</ConfirmButton>
        </>
      )
    }
    return <button type="button" onClick={() => run(() => api(`/tasks/${task.id}/join`, 'POST'))}>Volunteer for this</button>
  }

  const card = (task, withActions = true) => (
    <article key={task.id} className="card">
      <div className="row">
        {task.mine && <Badge value={task.status === 'open' ? task.mine.status : task.status} />}
        {!task.mine && <span className="badge neutral">Match {task.match.score}%</span>}
      </div>
      <h3>{task.title}</h3>
      <p className="muted">
        {task.area}
        {task.match.distance_km != null && ` · ${task.match.distance_km} km away`}
        {task.incident && ` · ${task.incident}`}
      </p>
      <p>{task.description}</p>
      {task.skills.length > 0 && (
        <p className="chips">
          {task.skills.map((skill) => (
            <span key={skill} className={task.match.matched_skills.includes(skill) ? 'chip on' : 'chip'}>
              {task.match.matched_skills.includes(skill) && '✓ '}{label(skill)}
            </span>
          ))}
        </p>
      )}
      <Meter name="Volunteers" value={task.filled} max={task.needed} />
      {task.contact && (
        <p className="notice">
          Contact {task.contact.name}: <a href={`tel:${task.contact.phone}`}>{task.contact.phone}</a>
        </p>
      )}
      {task.lat != null && (
        <p><a href={`https://www.openstreetmap.org/?mlat=${task.lat}&mlon=${task.lng}#map=16/${task.lat}/${task.lng}`} target="_blank" rel="noreferrer">Open location in map</a></p>
      )}
      {withActions && <div className="row">{actions(task)}</div>}
    </article>
  )

  return (
    <>
      <h1>My tasks</h1>
      <Notice error={actionError || error} />
      {live.length === 0 ? <Empty>You have no active tasks.</Empty> : <div className="grid">{live.map((t) => card(t))}</div>}
      <h2>Open tasks, best match first</h2>
      {open.length === 0 ? <Empty>No open tasks right now.</Empty> : <div className="grid">{open.map((t) => card(t))}</div>}
      {past.length > 0 && (
        <>
          <h2>History</h2>
          <div className="grid">{past.map((t) => card(t, false))}</div>
        </>
      )}
    </>
  )
}

export function Profile({ user, onSaved }) {
  const [saved, setSaved] = useState(false)
  return (
    <>
      <h1>Profile</h1>
      <p><Badge value={user.verified ? 'verified' : 'pending'} /> {user.email}</p>
      {saved && <p className="notice" role="status">Profile saved.</p>}
      <Form
        fields={PROFILE_FIELDS}
        initial={user}
        submitLabel="Save profile"
        onSubmit={async (body) => {
          setSaved(false)
          onSaved(await api('/auth/me', 'PUT', body))
          setSaved(true)
        }}
      />
    </>
  )
}

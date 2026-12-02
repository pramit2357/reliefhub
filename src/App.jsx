import { useEffect, useState } from 'react'
import { api, getToken, setToken } from './api.js'
import { Alerts, Dashboard, Manage, Requests, Tasks, Volunteers } from './pages/coordinator.jsx'
import { Home, RequestHelp, Shelters, SignIn, SignUp, Track } from './pages/public.jsx'
import { MyTasks, Profile } from './pages/volunteer.jsx'

const PUBLIC_LINKS = [['/', 'Home'], ['/help', 'Get help'], ['/track', 'Track request'], ['/shelters', 'Shelters']]
const LINKS = {
  volunteer: [['/my-tasks', 'My tasks'], ['/profile', 'Profile']],
  coordinator: [
    ['/dashboard', 'Dashboard'], ['/requests', 'Requests'], ['/tasks', 'Tasks'], ['/volunteers', 'Volunteers'],
    ['/manage/incidents', 'Incidents'], ['/manage/shelters', 'Manage shelters'], ['/manage/resources', 'Resources'],
    ['/manage/alerts', 'Alerts'],
  ],
}
const landing = (user) => (user.role === 'coordinator' ? '/dashboard' : '/my-tasks')

function useRoute() {
  const read = () => window.location.hash.replace(/^#/, '') || '/'
  const [route, setRoute] = useState(read)
  useEffect(() => {
    const update = () => {
      setRoute(read())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', update)
    return () => window.removeEventListener('hashchange', update)
  }, [])
  return route
}

export default function App() {
  const route = useRoute()
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(() => Boolean(getToken()))

  const refreshUser = () => api('/auth/me').then(setUser).catch(() => {})

  useEffect(() => {
    if (getToken()) refreshUser().finally(() => setLoading(false))
    const signedOut = () => setUser(null)
    window.addEventListener('signed-out', signedOut)
    return () => window.removeEventListener('signed-out', signedOut)
  }, [])

  const signIn = ({ token, user: account }) => {
    setToken(token)
    setUser(account)
    window.location.hash = landing(account)
  }
  const signOut = () => {
    setToken(null)
    setUser(null)
    window.location.hash = '/'
  }

  const page = () => {
    const [, section, detail] = route.split('/')
    const need = (role, element) => (user?.role === role ? element : <SignIn onSignIn={signIn} />)
    switch (section) {
      case '': return <Home user={user} />
      case 'help': return <RequestHelp />
      case 'track': return <Track key={detail} code={detail} />
      case 'shelters': return <Shelters />
      case 'login': return <SignIn onSignIn={signIn} />
      case 'register': return <SignUp onSignIn={signIn} />
      case 'my-tasks': return need('volunteer', <MyTasks user={user} refreshUser={refreshUser} />)
      case 'profile': return need('volunteer', <Profile user={user} onSaved={setUser} />)
      case 'dashboard': return need('coordinator', <Dashboard />)
      case 'requests': return need('coordinator', <Requests />)
      case 'tasks': return need('coordinator', <Tasks />)
      case 'volunteers': return need('coordinator', <Volunteers />)
      case 'manage':
        return need('coordinator', detail === 'alerts' ? <Alerts /> : <Manage key={detail} kind={detail} />)
      default: return <p>Page not found. <a href="#/">Go home</a></p>
    }
  }

  const link = ([path, text]) => (
    <a key={path} href={`#${path}`} aria-current={route === path ? 'page' : undefined}>{text}</a>
  )

  return (
    <>
      <header>
        <div className="bar">
          <a className="brand" href="#/"><span aria-hidden="true">✚</span> ReliefHub</a>
          <div className="account">
            {user ? (
              <>
                <span>{user.name} · {user.role}</span>
                <button type="button" className="ghost" onClick={signOut}>Sign out</button>
              </>
            ) : (
              <>
                <a href="#/login">Sign in</a>
                <a className="button" href="#/register">Volunteer</a>
              </>
            )}
          </div>
        </div>
        <nav aria-label="Main">{PUBLIC_LINKS.map(link)}</nav>
        {user && <nav className="staff" aria-label={`${user.role} tools`}>{LINKS[user.role].map(link)}</nav>}
      </header>
      <main>{loading ? <p>Loading…</p> : page()}</main>
      <footer>In immediate danger, call your local emergency number first (112 in India).</footer>
    </>
  )
}

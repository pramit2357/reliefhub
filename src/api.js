import { useCallback, useEffect, useState } from 'react'

const KEY = 'reliefhub.token'
export const getToken = () => localStorage.getItem(KEY)
export const setToken = (token) => (token ? localStorage.setItem(KEY, token) : localStorage.removeItem(KEY))

function describe(detail) {
  if (typeof detail === 'string') return detail
  if (!Array.isArray(detail)) return null
  return detail
    .map((d) => [d.loc.slice(1).join('.'), d.msg.replace(/^Value error, /, '')].filter(Boolean).join(': '))
    .join('; ')
}

export async function api(path, method = 'GET', body) {
  const token = getToken()
  const headers = {}
  if (body) headers['Content-Type'] = 'application/json'
  if (token) headers.Authorization = `Bearer ${token}`

  let res
  try {
    res = await fetch(`/api${path}`, { method, headers, body: body && JSON.stringify(body) })
  } catch {
    throw new Error('Cannot reach the server. Check your connection and try again.')
  }
  const data = res.status === 204 ? null : await res.json().catch(() => null)
  if (!res.ok) {
    if (res.status === 401 && token) {
      setToken(null)
      window.dispatchEvent(new Event('signed-out'))
    }
    throw new Error(describe(data?.detail) || `Request failed (${res.status})`)
  }
  return data
}

/** Load a GET endpoint, optionally refreshing every `every` milliseconds. */
export function useData(path, every = 0) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const reload = useCallback(
    () =>
      api(path).then(
        (result) => {
          setData(result)
          setError('')
        },
        (e) => setError(e.message),
      ),
    [path],
  )
  useEffect(() => {
    reload()
    if (!every) return undefined
    const timer = setInterval(reload, every)
    return () => clearInterval(timer)
  }, [reload, every])
  return { data, error, reload }
}

/** Run a change, show its error if it fails, then refresh. */
export function useAction(reload) {
  const [error, setError] = useState('')
  const run = async (change) => {
    setError('')
    try {
      await change()
    } catch (e) {
      setError(e.message)
    }
    await reload()
  }
  return [error, run]
}

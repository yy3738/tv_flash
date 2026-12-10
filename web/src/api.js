const BASE = ''

async function api(path, opts = {}) {
  const res = await fetch(BASE + path, {
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  })
  const body = await res.json().catch(() => ({}))
  if (!res.ok) {
    const error = new Error(body.detail || res.statusText || ('HTTP ' + res.status))
    error.status = res.status
    throw error
  }
  return body
}

export const login = (username, password) =>
  api('/api/login', { method: 'POST', body: JSON.stringify({ username, password }) })

export const logout = () => api('/api/logout', { method: 'POST' })

export const getAccount = () => api('/api/account')

export const listDevices = () => api('/api/devices')

export const createDevice = (name) =>
  api('/api/devices', { method: 'POST', body: JSON.stringify({ name }) })

export const kickDevice = (id) =>
  api(`/api/devices/${id}/kick`, { method: 'POST' })

export const resetDeviceToken = (id) =>
  api(`/api/devices/${id}/token`, { method: 'POST' })

export const deleteDevice = (id) =>
  api(`/api/devices/${id}`, { method: 'DELETE' })

export const changePassword = (oldPassword, newPassword) =>
  api('/api/password', {
    method: 'POST',
    body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
  })

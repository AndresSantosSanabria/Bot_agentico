/* Cliente HTTP compartido del panel de control (JWT + manejo de errores). */

const BASE = '/api/v1'

export function getToken() {
  return localStorage.getItem('mdb_token')
}

export function getStoredUser() {
  try {
    const raw = localStorage.getItem('mdb_user')
    return raw ? JSON.parse(raw) : null
  } catch {
    return null
  }
}

export function saveSession(token, user) {
  localStorage.setItem('mdb_token', token)
  localStorage.setItem('mdb_user', JSON.stringify(user))
}

export function clearSession() {
  localStorage.removeItem('mdb_token')
  localStorage.removeItem('mdb_user')
}

function extractDetail(data) {
  if (!data) return 'Error de red'
  if (typeof data.detail === 'string') return data.detail
  if (Array.isArray(data.detail) && data.detail[0]) {
    const first = data.detail[0]
    return first.msg ? `${first.msg} (${first.loc?.slice(1).join('.') || ''})` : 'Datos invalidos'
  }
  return 'Error inesperado'
}

export async function api(path, { method = 'GET', body } = {}) {
  const headers = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`

  let response
  try {
    response = await fetch(BASE + path, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new Error('No se pudo conectar con el servidor')
  }

  if (response.status === 401) {
    clearSession()
    window.location.reload()
    throw new Error('Sesion expirada, vuelve a iniciar sesion')
  }

  const data = response.status === 204 ? null : await response.json().catch(() => null)
  if (!response.ok) throw new Error(extractDetail(data))
  return data
}

export const canEdit = (user) => user && (user.rol === 'admin' || user.rol === 'editor')

export async function upload(path, file) {
  const form = new FormData()
  form.append('file', file)
  const token = getToken()
  const response = await fetch(BASE + path, { method: 'POST', headers: token ? { Authorization: `Bearer ${token}` } : {}, body: form })
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new Error(extractDetail(data))
  return data
}

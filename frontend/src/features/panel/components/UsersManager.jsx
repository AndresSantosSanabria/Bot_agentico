import { useCallback, useEffect, useState } from 'react'
import { api } from '../api.js'

const ROLES = [
  { id: 'admin', label: 'admin — control total' },
  { id: 'editor', label: 'editor — solo sus sistemas' },
  { id: 'viewer', label: 'viewer — solo lectura' },
]

const EMPTY = {
  username: '',
  password: '',
  nombre: '',
  rol: 'viewer',
  sistemas_permitidos: [],
}

export default function UsersManager() {
  const [users, setUsers] = useState([])
  const [sistemas, setSistemas] = useState([])
  const [form, setForm] = useState(null)
  const [editingId, setEditingId] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [saving, setSaving] = useState(false)

  const load = useCallback(async () => {
    try {
      const [lista, catsistemas] = await Promise.all([api('/auth/usuarios'), api('/admin/sistemas')])
      setUsers(lista)
      setSistemas(catsistemas.sistemas || [])
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const set = (key, value) => setForm((f) => ({ ...f, [key]: value }))

  const toggleSistema = (sistema) =>
    setForm((f) => ({
      ...f,
      sistemas_permitidos: f.sistemas_permitidos.includes(sistema)
        ? f.sistemas_permitidos.filter((s) => s !== sistema)
        : [...f.sistemas_permitidos, sistema],
    }))

  const openCreate = () => {
    setEditingId(null)
    setForm({ ...EMPTY })
    setError('')
    setNotice('')
  }

  const openEdit = (user) => {
    setEditingId(user.id)
    setForm({
      username: user.username,
      password: '',
      nombre: user.nombre || '',
      rol: user.rol,
      sistemas_permitidos: [...(user.sistemas_permitidos || [])],
    })
    setError('')
    setNotice('')
  }

  const save = async (event) => {
    event.preventDefault()
    setError('')
    setSaving(true)
    try {
      if (editingId) {
        const body = {
          nombre: form.nombre,
          rol: form.rol,
          sistemas_permitidos: form.sistemas_permitidos,
        }
        if (form.password) body.password = form.password
        await api(`/auth/usuarios/${editingId}`, { method: 'PUT', body })
        setNotice(`Usuario "${form.username}" actualizado`)
      } else {
        await api('/auth/usuarios', {
          method: 'POST',
          body: {
            username: form.username,
            password: form.password,
            nombre: form.nombre,
            rol: form.rol,
            sistemas_permitidos: form.sistemas_permitidos,
          },
        })
        setNotice(`Usuario "${form.username}" creado`)
      }
      setForm(null)
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const remove = async (user) => {
    if (!window.confirm(`¿Dar de baja al usuario "${user.username}"?`)) return
    try {
      await api(`/auth/usuarios/${user.id}`, { method: 'DELETE' })
      setNotice(`Usuario "${user.username}" dado de baja`)
      await load()
    } catch (err) {
      setError(err.message)
    }
  }

  const rolBadge = (rol) =>
    rol === 'admin' ? 'badge-purple' : rol === 'editor' ? 'badge-blue' : 'badge'

  return (
    <>
      <div className="page-header">
        <div>
          <h2>Usuarios y permisos</h2>
          <p>
            Control de acceso basado en roles (RBAC). Los editores solo podrán modificar
            flujos e intenciones de sus <em>sistemas permitidos</em>.
          </p>
        </div>
        <div className="header-actions">
          <button type="button" className="btn btn-primary" onClick={openCreate}>
            + Nuevo usuario
          </button>
        </div>
      </div>

      {error && !form && <div className="alert alert-error">{error}</div>}
      {notice && !form && <div className="alert alert-success">{notice}</div>}

      {form && (
        <form className="card" onSubmit={save}>
          <h3>{editingId ? `Editando: ${form.username}` : 'Nuevo usuario'}</h3>
          {error && <div className="alert alert-error">{error}</div>}

          <div className="form-grid">
            <div className="field">
              <label htmlFor="u-username">Usuario</label>
              <input
                id="u-username"
                value={form.username}
                onChange={(e) => set('username', e.target.value)}
                disabled={!!editingId}
                required
                minLength={3}
              />
            </div>

            <div className="field">
              <label htmlFor="u-password">
                {editingId ? 'Nueva contraseña (opcional)' : 'Contraseña'}
              </label>
              <input
                id="u-password"
                type="password"
                value={form.password}
                onChange={(e) => set('password', e.target.value)}
                required={!editingId}
                minLength={6}
                autoComplete="new-password"
              />
            </div>

            <div className="field">
              <label htmlFor="u-nombre">Nombre visible</label>
              <input
                id="u-nombre"
                value={form.nombre}
                onChange={(e) => set('nombre', e.target.value)}
                placeholder="Ana Pérez"
              />
            </div>

            <div className="field">
              <label htmlFor="u-rol">Rol</label>
              <select id="u-rol" value={form.rol} onChange={(e) => set('rol', e.target.value)}>
                {ROLES.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="full">
              <label className="muted" style={{ fontSize: 12, fontWeight: 600 }}>
                SISTEMAS PERMITIDOS (para rol editor)
              </label>
              <div className="chip-row" style={{ marginTop: 8 }}>
                {(sistemas.length ? sistemas : ['keycloak', 'supervisa']).map((s) => (
                  <label className="chip" key={s} style={{ display: 'inline-flex', gap: 6, alignItems: 'center' }}>
                    <input
                      type="checkbox"
                      checked={form.sistemas_permitidos.includes(s)}
                      onChange={() => toggleSistema(s)}
                      disabled={form.rol !== 'editor'}
                    />
                    {s}
                  </label>
                ))}
              </div>
              {form.rol !== 'editor' && (
                <span className="hint">Los sistemas solo aplican al rol editor.</span>
              )}
            </div>
          </div>

          <div className="form-actions">
            <button type="button" className="btn" onClick={() => setForm(null)}>
              Cancelar
            </button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Guardando…' : 'Guardar usuario'}
            </button>
          </div>
        </form>
      )}

      <div className="card">
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <th>Usuario</th>
                <th>Nombre</th>
                <th>Rol</th>
                <th>Sistemas</th>
                <th>Estado</th>
                <th>Acciones</th>
              </tr>
            </thead>
            <tbody>
              {users.map((u) => (
                <tr key={u.id}>
                  <td className="mono">{u.username}</td>
                  <td>{u.nombre || '—'}</td>
                  <td>
                    <span className={`badge ${rolBadge(u.rol)}`}>{u.rol}</span>
                  </td>
                  <td>
                    <div className="keyword-chips">
                      {(u.sistemas_permitidos || []).length === 0 && <span className="muted">todos</span>}
                      {(u.sistemas_permitidos || []).map((s) => (
                        <span key={s}>{s}</span>
                      ))}
                    </div>
                  </td>
                  <td>
                    {u.activo ? (
                      <span className="badge badge-green">activo</span>
                    ) : (
                      <span className="badge badge-red">baja</span>
                    )}
                  </td>
                  <td>
                    <div className="table-actions">
                      <button type="button" className="btn btn-sm" onClick={() => openEdit(u)}>
                        Editar
                      </button>
                      {u.activo && (
                        <button type="button" className="btn btn-danger btn-sm" onClick={() => remove(u)}>
                          Dar de baja
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  )
}

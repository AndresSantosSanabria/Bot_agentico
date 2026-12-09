import { useCallback, useEffect, useState } from 'react'
import { api, canEdit } from '../api.js'

const EMPTY_NODE = {
  id: '',
  sistema: 'keycloak',
  titulo: '',
  respuesta_texto: '',
  manual_url: '',
  palabras_clave: '',
  requiere_agente: false,
  es_clarificacion: false,
  botones: [],
}

function toForm(node) {
  if (!node) return EMPTY_NODE
  return {
    ...node,
    manual_url: node.manual_url || '',
    palabras_clave: (node.palabras_clave || []).join(', '),
    botones: (node.botones || []).map((b) => ({ label: b.label, next_node_id: b.next_node_id })),
  }
}

function toPayload(form, existingId) {
  return {
    id: existingId || form.id.trim(),
    sistema: form.sistema.trim(),
    titulo: form.titulo.trim(),
    respuesta_texto: form.respuesta_texto.trim(),
    manual_url: form.manual_url.trim() || null,
    palabras_clave: form.palabras_clave
      .split(',')
      .map((k) => k.trim().toLowerCase())
      .filter(Boolean),
    requiere_agente: !!form.requiere_agente,
    es_clarificacion: !!form.es_clarificacion,
    botones: form.botones
      .filter((b) => b.label.trim() && b.next_node_id.trim())
      .map((b) => ({ label: b.label.trim(), next_node_id: b.next_node_id.trim() })),
  }
}

export default function NodesManager({ user, sistemas }) {
  const editable = canEdit(user)
  const [nodes, setNodes] = useState([])
  const [filter, setFilter] = useState('')
  const [form, setForm] = useState(null) // null = oculto
  const [editingId, setEditingId] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [saving, setSaving] = useState(false)

  const load = useCallback(async () => {
    try {
      const query = filter ? `?sistema=${encodeURIComponent(filter)}` : ''
      const data = await api(`/admin/nodos${query}`)
      setNodes(data)
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [filter])

  useEffect(() => {
    load()
  }, [load])

  const set = (key, value) => setForm((f) => ({ ...f, [key]: value }))

  const openCreate = () => {
    setEditingId(null)
    setForm({ ...EMPTY_NODE, sistema: filter || (sistemas[0] ?? 'keycloak') })
    setNotice('')
    setError('')
  }

  const openEdit = (node) => {
    setEditingId(node.id)
    setForm(toForm(node))
    setNotice('')
    setError('')
  }

  const closeForm = () => {
    setForm(null)
    setError('')
  }

  const save = async (event) => {
    event.preventDefault()
    setError('')
    setSaving(true)
    try {
      const payload = toPayload(form, editingId)
      if (editingId) {
        const { id, ...update } = payload
        await api(`/admin/nodos/${encodeURIComponent(editingId)}`, { method: 'PUT', body: update })
        setNotice(`Nodo "${id}" actualizado`)
      } else {
        await api('/admin/nodos', { method: 'POST', body: payload })
        setNotice(`Nodo "${payload.id}" creado`)
      }
      setForm(null)
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const remove = async (node) => {
    if (!window.confirm(`¿Eliminar el nodo "${node.titulo}"? Sus frases ancla asociadas tambien se eliminaran.`)) return
    try {
      await api(`/admin/nodos/${encodeURIComponent(node.id)}`, { method: 'DELETE' })
      setNotice(`Nodo "${node.id}" eliminado`)
      await load()
    } catch (err) {
      setError(err.message)
    }
  }

  const setBoton = (index, key, value) =>
    setForm((f) => ({
      ...f,
      botones: f.botones.map((b, i) => (i === index ? { ...b, [key]: value } : b)),
    }))

  const addBoton = () =>
    setForm((f) => ({ ...f, botones: [...f.botones, { label: '', next_node_id: '' }] }))

  const removeBoton = (index) =>
    setForm((f) => ({ ...f, botones: f.botones.filter((_, i) => i !== index) }))

  return (
    <>
      <div className="page-header">
        <div>
          <h2>Flujos y respuestas quemadas</h2>
          <p>
            Nivel 0 del orquestador: nodos deterministas que responden con 0 tokens de LLM.
            Los botones definen el árbol de continuación y las palabras clave disparan la
            respuesta exacta.
          </p>
        </div>
        <div className="header-actions">
          <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filtrar por sistema">
            <option value="">Todos los sistemas</option>
            {sistemas.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>
          {editable && (
            <button type="button" className="btn btn-primary" onClick={openCreate}>
              + Nuevo nodo
            </button>
          )}
        </div>
      </div>

      {error && !form && <div className="alert alert-error">{error}</div>}
      {notice && !form && <div className="alert alert-success">{notice}</div>}

      {form && (
        <form className="card" onSubmit={save}>
          <h3>{editingId ? `Editando: ${editingId}` : 'Nuevo nodo de respuesta'}</h3>
          {error && <div className="alert alert-error">{error}</div>}

          <div className="form-grid">
            <div className="field">
              <label htmlFor="n-id">ID del nodo</label>
              <input
                id="n-id"
                value={form.id}
                onChange={(e) => set('id', e.target.value)}
                disabled={!!editingId}
                pattern="[a-z0-9\-_]+"
                placeholder="keycloak_password"
                required
              />
              <span className="hint">minúsculas, números, guiones y guion bajo</span>
            </div>

            <div className="field">
              <label htmlFor="n-sistema">Sistema</label>
              <select id="n-sistema" value={form.sistema} onChange={(e) => set('sistema', e.target.value)} required>
                {(sistemas.length ? sistemas : ['keycloak', 'supervisa', 'global']).map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="n-titulo">Título</label>
              <input
                id="n-titulo"
                value={form.titulo}
                onChange={(e) => set('titulo', e.target.value)}
                placeholder="Recuperar contraseña"
                required
              />
            </div>

            <div className="field">
              <label htmlFor="n-manual">URL del manual (opcional)</label>
              <input
                id="n-manual"
                type="url"
                value={form.manual_url}
                onChange={(e) => set('manual_url', e.target.value)}
                placeholder="https://docs…/manual.pdf"
              />
            </div>

            <div className="field full">
              <label htmlFor="n-texto">Respuesta quemada</label>
              <textarea
                id="n-texto"
                value={form.respuesta_texto}
                onChange={(e) => set('respuesta_texto', e.target.value)}
                placeholder="Texto que verá el usuario…"
                required
              />
            </div>

            <div className="field full">
              <label htmlFor="n-keywords">Palabras clave exactas (separadas por coma)</label>
              <input
                id="n-keywords"
                value={form.palabras_clave}
                onChange={(e) => set('palabras_clave', e.target.value)}
                placeholder="olvide mi clave, resetear contrasena"
              />
              <div className="keyword-chips">
                {form.palabras_clave
                  .split(',')
                  .map((k) => k.trim())
                  .filter(Boolean)
                  .map((k) => (
                    <span key={k}>{k}</span>
                  ))}
              </div>
            </div>

            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={form.requiere_agente}
                onChange={(e) => set('requiere_agente', e.target.checked)}
              />
              Requiere escalar a agente (hub-and-spoke)
            </label>

            <label className="checkbox-row">
              <input
                type="checkbox"
                checked={form.es_clarificacion}
                onChange={(e) => set('es_clarificacion', e.target.checked)}
              />
              Nodo de clarificación (confianza baja)
            </label>

            <div className="full">
              <div className="buttons-builder">
                <div className="builder-title">Constructor visual de botones</div>
                {form.botones.length === 0 && (
                  <span className="muted" style={{ fontSize: 12.5 }}>
                    Sin botones: el nodo terminará la conversación.
                  </span>
                )}
                {form.botones.map((b, index) => (
                  <div className="button-row" key={index}>
                    <input
                      value={b.label}
                      onChange={(e) => setBoton(index, 'label', e.target.value)}
                      placeholder="Etiqueta del botón"
                      required
                    />
                    <input
                      value={b.next_node_id}
                      onChange={(e) => setBoton(index, 'next_node_id', e.target.value)}
                      placeholder="nodo_destino (id)"
                      required
                    />
                    <button type="button" className="btn btn-danger btn-sm" onClick={() => removeBoton(index)}>
                      ✕
                    </button>
                  </div>
                ))}
                <div>
                  <button type="button" className="btn btn-sm" onClick={addBoton}>
                    + Añadir botón
                  </button>
                </div>
              </div>
            </div>
          </div>

          <div className="form-actions">
            <button type="button" className="btn" onClick={closeForm}>
              Cancelar
            </button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Guardando…' : 'Guardar nodo'}
            </button>
          </div>
        </form>
      )}

      <div className="card">
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <th>ID</th>
                <th>Sistema</th>
                <th>Título</th>
                <th>Keywords</th>
                <th>Botones</th>
                <th>Flags</th>
                {editable && <th>Acciones</th>}
              </tr>
            </thead>
            <tbody>
              {nodes.length === 0 && (
                <tr>
                  <td colSpan={editable ? 7 : 6}>
                    <div className="empty-state">No hay nodos para este filtro.</div>
                  </td>
                </tr>
              )}
              {nodes.map((node) => (
                <tr key={node.id}>
                  <td className="mono">{node.id}</td>
                  <td>
                    <span className="badge badge-blue">{node.sistema}</span>
                  </td>
                  <td>
                    <strong>{node.titulo}</strong>
                    <div className="muted" style={{ fontSize: 12, maxWidth: 380 }}>
                      {node.respuesta_texto.slice(0, 110)}
                      {node.respuesta_texto.length > 110 ? '…' : ''}
                    </div>
                  </td>
                  <td style={{ maxWidth: 180 }}>
                    <div className="keyword-chips">
                      {(node.palabras_clave || []).slice(0, 4).map((k) => (
                        <span key={k}>{k}</span>
                      ))}
                      {(node.palabras_clave || []).length > 4 && (
                        <span>+{node.palabras_clave.length - 4}</span>
                      )}
                    </div>
                  </td>
                  <td>
                    {(node.botones || []).length === 0 && <span className="muted">—</span>}
                    <div className="keyword-chips">
                      {(node.botones || []).map((b) => (
                        <span key={`${b.label}-${b.next_node_id}`} title={b.next_node_id}>
                          {b.label}
                        </span>
                      ))}
                    </div>
                  </td>
                  <td>
                    {node.requiere_agente && <span className="badge badge-amber">agente</span>}{' '}
                    {node.es_clarificacion && <span className="badge badge-purple">clarificación</span>}{' '}
                    {!node.requiere_agente && !node.es_clarificacion && <span className="badge badge-green">quemado</span>}
                  </td>
                  {editable && (
                    <td>
                      <div className="table-actions">
                        <button type="button" className="btn btn-sm" onClick={() => openEdit(node)}>
                          Editar
                        </button>
                        <button type="button" className="btn btn-danger btn-sm" onClick={() => remove(node)}>
                          Eliminar
                        </button>
                      </div>
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  )
}

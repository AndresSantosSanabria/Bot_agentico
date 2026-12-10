import { useCallback, useEffect, useState } from 'react'
import { api, canEdit } from '../api.js'

const TIPOS = [
  { id: 'duda_operativa', label: 'Duda operativa', badge: 'badge-blue' },
  { id: 'error_bloqueo', label: 'Error / bloqueo', badge: 'badge-red' },
  { id: 'solicitud_accion', label: 'Solicitud de acción', badge: 'badge-green' },
  { id: 'ambiguo', label: 'Ambiguo', badge: 'badge-purple' },
]

const EMPTY = { texto: '', sistema: '', tipo_intencion: 'duda_operativa', nodo_destino_id: '' }

const tipoInfo = (id) => TIPOS.find((t) => t.id === id) || TIPOS[0]

export default function IntentsManager({ user, sistemas }) {
  const editable = canEdit(user)
  const [rows, setRows] = useState([])
  const [nodes, setNodes] = useState([])
  const [filter, setFilter] = useState('')
  const [form, setForm] = useState(null)
  const [editingId, setEditingId] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [saving, setSaving] = useState(false)
  const [syncing, setSyncing] = useState(false)

  const load = useCallback(async () => {
    try {
      const query = filter ? `?sistema=${encodeURIComponent(filter)}` : ''
      const [intenciones, nodos] = await Promise.all([
        api(`/admin/intenciones${query}`),
        api(`/admin/nodos${query}`),
      ])
      setRows(intenciones)
      setNodes(nodos)
      setError('')
    } catch (err) {
      setError(err.message)
    }
  }, [filter])

  useEffect(() => {
    load()
  }, [load])

  const pending = rows.filter((r) => !r.tiene_embedding).length

  const set = (key, value) => setForm((f) => ({ ...f, [key]: value }))

  const openCreate = () => {
    setEditingId(null)
    setForm({ ...EMPTY, sistema: filter || '', nodo_destino_id: nodes[0]?.id || '' })
    setNotice('')
    setError('')
  }

  const openEdit = (row) => {
    setEditingId(row.id)
    setForm({
      texto: row.texto,
      sistema: row.sistema || '',
      tipo_intencion: row.tipo_intencion,
      nodo_destino_id: row.nodo_destino_id,
    })
    setNotice('')
    setError('')
  }

  const save = async (event) => {
    event.preventDefault()
    setError('')
    setSaving(true)
    try {
      const payload = {
        texto: form.texto.trim(),
        sistema: form.sistema.trim() || null,
        tipo_intencion: form.tipo_intencion,
        nodo_destino_id: form.nodo_destino_id,
      }
      if (editingId) {
        await api(`/admin/intenciones/${editingId}`, { method: 'PUT', body: payload })
        setNotice('Intención actualizada (pendiente de re-vectorizar)')
      } else {
        await api('/admin/intenciones', { method: 'POST', body: payload })
        setNotice('Intención creada (pendiente de vectorizar)')
      }
      setForm(null)
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const remove = async (row) => {
    if (!window.confirm(`¿Eliminar la frase ancla "${row.texto}"?`)) return
    try {
      await api(`/admin/intenciones/${row.id}`, { method: 'DELETE' })
      setNotice('Intención eliminada')
      await load()
    } catch (err) {
      setError(err.message)
    }
  }

  const sync = async () => {
    setSyncing(true)
    setError('')
    try {
      const result = await api('/admin/intenciones/sync-embeddings', { method: 'POST' })
      setNotice(
        `Vectorizadas: ${result.sincronizadas} · pendientes: ${result.pendientes}` +
          (result.detalle ? ` (${result.detalle})` : ''),
      )
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setSyncing(false)
    }
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h2>Intenciones y frases ancla</h2>
          <p>
            Nivel 1 del orquestador: cada frase natural se vectoriza con{' '}
            <code>text-embedding-3-small</code> y se busca por similitud coseno en{' '}
            <code>pgvector</code> (índice HNSW). La zona gris 0.72 – 0.84 consulta el
            micro-clasificador JSON.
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
            <>
              <button type="button" className="btn" onClick={sync} disabled={syncing}>
                {syncing ? 'Sincronizando…' : `Sincronizar embeddings${pending ? ` (${pending})` : ''}`}
              </button>
              <button type="button" className="btn btn-primary" onClick={openCreate}>
                + Nueva frase ancla
              </button>
            </>
          )}
        </div>
      </div>

      {error && !form && <div className="alert alert-error">{error}</div>}
      {notice && !form && <div className="alert alert-success">{notice}</div>}

      {form && (
        <form className="card" onSubmit={save}>
          <h3>{editingId ? 'Editar frase ancla' : 'Nueva frase ancla'}</h3>
          {error && <div className="alert alert-error">{error}</div>}

          <div className="form-grid">
            <div className="field full">
              <label htmlFor="i-texto">Frase natural del usuario (utterance)</label>
              <input
                id="i-texto"
                value={form.texto}
                onChange={(e) => set('texto', e.target.value)}
                placeholder="olvide mi clave de keycloak"
                required
                minLength={3}
              />
            </div>

            <div className="field">
              <label htmlFor="i-sistema">Sistema (vacío = global)</label>
              <select id="i-sistema" value={form.sistema} onChange={(e) => set('sistema', e.target.value)}>
                <option value="">global (ambas plataformas)</option>
                {sistemas
                  .filter((s) => s !== 'global')
                  .map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="i-tipo">Tipo de intención</label>
              <select
                id="i-tipo"
                value={form.tipo_intencion}
                onChange={(e) => set('tipo_intencion', e.target.value)}
              >
                {TIPOS.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="i-destino">Nodo destino</label>
              <select
                id="i-destino"
                value={form.nodo_destino_id}
                onChange={(e) => set('nodo_destino_id', e.target.value)}
                required
              >
                <option value="" disabled>
                  Selecciona un nodo…
                </option>
                {nodes.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.id} — {n.titulo}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="form-actions">
            <button type="button" className="btn" onClick={() => setForm(null)}>
              Cancelar
            </button>
            <button type="submit" className="btn btn-primary" disabled={saving}>
              {saving ? 'Guardando…' : 'Guardar intención'}
            </button>
          </div>
        </form>
      )}

      <div className="card">
        <div className="table-wrap">
          <table className="data">
            <thead>
              <tr>
                <th>Frase ancla</th>
                <th>Sistema</th>
                <th>Tipo</th>
                <th>Nodo destino</th>
                <th>Embedding</th>
                {editable && <th>Acciones</th>}
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && (
                <tr>
                  <td colSpan={editable ? 6 : 5}>
                    <div className="empty-state">No hay frases ancla para este filtro.</div>
                  </td>
                </tr>
              )}
              {rows.map((row) => {
                const info = tipoInfo(row.tipo_intencion)
                return (
                  <tr key={row.id}>
                    <td style={{ maxWidth: 340 }}>{row.texto}</td>
                    <td>
                      <span className="badge badge-blue">{row.sistema || 'global'}</span>
                    </td>
                    <td>
                      <span className={`badge ${info.badge}`}>{info.label}</span>
                    </td>
                    <td className="mono">{row.nodo_destino_id}</td>
                    <td>
                      {row.tiene_embedding ? (
                        <span className="badge badge-green">vectorizado</span>
                      ) : (
                        <span className="badge badge-amber">pendiente</span>
                      )}
                    </td>
                    {editable && (
                      <td>
                        <div className="table-actions">
                          <button type="button" className="btn btn-sm" onClick={() => openEdit(row)}>
                            Editar
                          </button>
                          <button type="button" className="btn btn-danger btn-sm" onClick={() => remove(row)}>
                            Eliminar
                          </button>
                        </div>
                      </td>
                    )}
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>
    </>
  )
}

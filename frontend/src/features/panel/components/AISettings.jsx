import { useEffect, useState } from 'react'
import { api } from '../api.js'

export default function AISettings() {
  const [token, setToken] = useState('')
  const [hasToken, setHasToken] = useState(false)
  const [guided, setGuided] = useState(true)
  const [baseUrl, setBaseUrl] = useState('')
  const [embeddingModel, setEmbeddingModel] = useState('text-embedding-3-small')
  const [intentModel, setIntentModel] = useState('gpt-4o-mini')
  const [guideModel, setGuideModel] = useState('gpt-4o-mini')
  const [clearToken, setClearToken] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    api('/admin/configuracion/ia')
      .then((data) => {
        setHasToken(data.tiene_token)
        setGuided(data.guia_diagnostico)
        setBaseUrl(data.base_url || '')
        setEmbeddingModel(data.embedding_model)
        setIntentModel(data.intent_model)
        setGuideModel(data.guide_model)
      })
      .catch((err) => setError(err.message))
  }, [])

  const save = async (event) => {
    event.preventDefault()
    setBusy(true)
    setMessage('')
    setError('')
    try {
      const data = await api('/admin/configuracion/ia', {
        method: 'PUT',
        body: {
          api_key: token.trim() || null,
          clear_token: clearToken,
          guia_diagnostico: guided,
          base_url: baseUrl.trim(),
          embedding_model: embeddingModel.trim(),
          intent_model: intentModel.trim(),
          guide_model: guideModel.trim(),
        },
      })
      setHasToken(data.tiene_token)
      setToken('')
      setClearToken(false)
      setMessage('Configuración guardada.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <header className="page-header">
        <div><h1>Orquestador de IA</h1><p>Asigna un modelo distinto a cada tarea de inteligencia del bot.</p></div>
      </header>
      <form className="card ai-settings-card" onSubmit={save}>
        <h2>Proveedor compatible con OpenAI</h2>
        <p className="muted">Configura el endpoint y el modelo por función. El token se cifra y nunca se vuelve a mostrar.</p>
        <label className="field"><span>URL base del proveedor (opcional)</span>
          <input type="url" value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="https://api.openai.com/v1" />
          <small className="hint">Déjalo vacío para usar el endpoint predeterminado de OpenAI.</small>
        </label>
        <div className="ai-model-grid">
          <label className="field"><span>Modelo de embeddings</span><input value={embeddingModel} onChange={(event) => setEmbeddingModel(event.target.value)} /><small className="hint">Debe producir vectores de 1536 dimensiones para coincidir con la base actual.</small></label>
          <label className="field"><span>Modelo de clasificación de intención</span><input value={intentModel} onChange={(event) => setIntentModel(event.target.value)} /></label>
          <label className="field"><span>Modelo de guía y diagnóstico</span><input value={guideModel} onChange={(event) => setGuideModel(event.target.value)} /></label>
        </div>
        <label className="field">
          <span>Token API</span>
          <input type="password" autoComplete="new-password" value={token}
            onChange={(event) => { setToken(event.target.value); setClearToken(false) }}
            placeholder={hasToken ? 'Token configurado; escribe uno nuevo para reemplazarlo' : 'Pega aquí tu token API'} />
          <small className="hint">Estado: {hasToken ? 'token configurado' : 'sin token configurado'}</small>
        </label>
        {hasToken && <label className="checkbox-row"><input type="checkbox" checked={clearToken}
          onChange={(event) => { setClearToken(event.target.checked); setToken('') }} />Quitar el token guardado</label>}
        <label className="checkbox-row ai-toggle"><input type="checkbox" checked={guided}
          onChange={(event) => setGuided(event.target.checked)} />Activar orquestación conversacional para diagnósticos</label>
        <p className="hint">La clasificación de intención elige una ruta existente; el modelo de guía se usa solo en errores con manual asociado y sus seguimientos. Los botones y rutas deterministas no llaman al modelo de guía.</p>
        {message && <p className="success-text">{message}</p>}
        {error && <p className="error-text">{error}</p>}
        <button className="btn btn-primary" disabled={busy} type="submit">{busy ? 'Guardando…' : 'Guardar configuración'}</button>
      </form>
    </>
  )
}

import { useEffect, useRef, useState } from 'react'
import { api } from '../api.js'

const MASCOT = '/andi-avatar.png'
const SEARCHING_MASCOT = '/andi-searching.png'

// Misma animación de turno que el widget: oso con lupa al menos SEARCH_MIN_MS
// (time sleep) → cambia a "¡Listo!" (FOUND_MS) → respuesta con fundido.
const SEARCH_MIN_MS = 1000
const FOUND_MS = 450

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

const RUTAS = {
  nivel_0: { label: 'Nivel 0 · Determinista', cls: 'ruta-nivel_0' },
  vector: { label: 'Nivel 1 · Vector (alta)', cls: 'ruta-vector' },
  llm_json: { label: 'Nivel 1 · LLM JSON (zona gris)', cls: 'ruta-llm_json' },
  clarificacion: { label: 'Clarificación', cls: 'ruta-clarificacion' },
}

function newSessionId() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID()
  return `sim-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

export default function LiveSimulator({ user, sistemas }) {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [audit, setAudit] = useState(null)
  // 'idle' → sin turno · 'searching' → oso con lupa · 'found' → ya sabe la respuesta
  const [phase, setPhase] = useState('idle')
  const [error, setError] = useState('')
  const loading = phase !== 'idle'
  const sessionId = useRef(newSessionId())
  const logRef = useRef(null)

  useEffect(() => {
    setMessages([])
    setAudit(null)
    send('', null)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight
  }, [messages, phase])

  async function send(text, actionId) {
    const startedAt = Date.now()
    setPhase('searching')
    setError('')
    const content = text ?? input
    if (content) {
      setMessages((prev) => [...prev, { role: 'user', text: content }])
      setInput('')
    }
    try {
      const data = await api('/chat', {
        method: 'POST',
        body: {
          message: content || '',
          session_id: sessionId.current,
          sistema: null,
          action_id: actionId || null,
        },
      })
      // time sleep: la animación del oso buscando siempre se ve completa…
      const restante = SEARCH_MIN_MS - (Date.now() - startedAt)
      if (restante > 0) await sleep(restante)
      // …y al saber la respuesta la animación CAMBIA a "¡Listo!".
      setPhase('found')
      await sleep(FOUND_MS)
      sessionId.current = data.session_id
      setAudit(data.audit)
      setMessages((prev) => [
        ...prev,
        {
          role: 'bot',
          title: data.reply.titulo,
          text: data.reply.texto,
          manual: data.reply.manual_url,
          botones: data.reply.botones || [],
          agente: data.reply.requiere_agente,
        },
      ])
    } catch (err) {
      setError(err.message)
    } finally {
      setPhase('idle')
    }
  }

  const submit = (event) => {
    event.preventDefault()
    if (!input.trim() || loading) return
    send(input.trim(), null)
  }

  return (
    <>
      <div className="page-header">
        <div>
          <h2>Simulador en vivo</h2>
          <p>
            Prueba el orquestador en cascada y observa la auditoría de cada turno: ruta
            ejecutada (Nivel 0 / Vector / LLM JSON / Clarificación), sistema, intención,
            confianza y si escala a agente.
          </p>
        </div>
        <div className="header-actions">
          <button
            type="button"
            className="btn"
            onClick={() => {
              sessionId.current = newSessionId()
              setMessages([])
              setAudit(null)
              send('', null)
            }}
          >
            Reiniciar sesión
          </button>
        </div>
      </div>

      {error && <div className="alert alert-error">{error}</div>}

      <div className="simulator-layout">
        <div className="card chat-panel">
          <div className="chat-log" ref={logRef}>
            {messages.map((m, i) =>
              m.role === 'user' ? (
                <div className="chat-bubble user" key={i}>
                  {m.text}
                </div>
              ) : (
                <div className="chat-bubble bot" key={i}>
                  {m.title && <div className="bubble-title">{m.title}</div>}
                  {m.text}
                  {m.manual && (
                    <>
                      <br />
                      <a href={m.manual} target="_blank" rel="noreferrer">
                        📄 Ver manual de usuario
                      </a>
                    </>
                  )}
                  {m.agente && <div className="agent-badge">⚡ Escalado a agente (requiere_agente)</div>}
                  {!!m.botones?.length && (
                    <div className="chip-row">
                      {m.botones.map((b) => (
                        <button
                          type="button"
                          className="chip"
                          key={`${b.action_id}-${b.label}`}
                          disabled={loading}
                          onClick={() => send(b.label, b.action_id)}
                        >
                          {b.label}
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              ),
            )}
            {phase !== 'idle' && (
              <div
                className={`sim-search ${phase}`}
                aria-live="polite"
                aria-label={phase === 'found' ? 'Respondiendo' : 'Andi está buscando'}
              >
                <img src={phase === 'found' ? MASCOT : SEARCHING_MASCOT} alt="" />
                <span className="search-label">
                  {phase === 'found' ? '¡Listo!' : 'Andi está buscando tu respuesta…'}
                </span>
                {phase === 'searching' ? (
                  <span className="search-dots" aria-hidden="true">
                    <i />
                    <i />
                    <i />
                  </span>
                ) : (
                  <span className="search-check" aria-hidden="true">
                    ✓
                  </span>
                )}
              </div>
            )}
          </div>

          <form className="chat-input-row" onSubmit={submit}>
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Escribe una consulta de prueba…"
              disabled={loading}
            />
            <button type="submit" className="btn btn-primary" disabled={loading || !input.trim()}>
              Enviar
            </button>
          </form>
        </div>

        <div className="card audit-card">
          <h3>Auditoría del último turno</h3>
          {!audit && <div className="empty-state">Envía un mensaje para ver la auditoría.</div>}
          {audit && (
            <>
              <dl>
                <dt>Ruta</dt>
                <dd>
                  <span className={`ruta-pill ${RUTAS[audit.ruta]?.cls || ''}`}>
                    {RUTAS[audit.ruta]?.label || audit.ruta}
                  </span>
                </dd>

                <dt>Sistema</dt>
                <dd>{audit.sistema || '—'}</dd>

                <dt>Intención</dt>
                <dd>{audit.intencion || '—'}</dd>

                <dt>Confianza</dt>
                <dd>
                  {audit.confianza !== null && audit.confianza !== undefined ? (
                    <>
                      {(audit.confianza * 100).toFixed(1)}%
                      <div className="meter">
                        <div style={{ width: `${Math.round(audit.confianza * 100)}%` }} />
                      </div>
                    </>
                  ) : (
                    '—'
                  )}
                </dd>

                <dt>Escala a agente</dt>
                <dd>{audit.escala_a_agente ? 'Sí' : 'No'}</dd>

                <dt>Motivo</dt>
                <dd className="mono">{audit.motivo}</dd>
              </dl>

              <div className="muted" style={{ fontSize: 12, marginTop: 14 }}>
                Sesión: <span className="mono">{sessionId.current.slice(0, 8)}…</span> · estado en
                Redis (TTL 30 min)
              </div>
            </>
          )}
        </div>
      </div>
    </>
  )
}

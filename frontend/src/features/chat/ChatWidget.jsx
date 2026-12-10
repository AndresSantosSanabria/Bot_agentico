import { useEffect, useRef, useState } from 'react'

const MASCOT = '/andi-avatar.png'
const SEARCHING_MASCOT = '/andi-searching.png'
const WELCOME_ART = '/andi-welcome.png'

// Animación de turno: el oso con lupa "buscando" se ve al menos SEARCH_MIN_MS
// (time sleep: aunque el backend responda en milisegundos, la animación se
// completa); al llegar la respuesta cambia a "¡Listo!" (FOUND_MS) y entra el
// mensaje con fundido.
const SEARCH_MIN_MS = 1000
const FOUND_MS = 450

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

function newSessionId() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID()
  return `w-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

function SendIcon() {
  return (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M3.4 20.4 21 12 3.4 3.6 3.4 10.2 15 12 3.4 13.8Z"
        fill="currentColor"
      />
    </svg>
  )
}

export default function ChatWidget({ sistema = 'general', onClose }) {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  // 'idle' → sin turno · 'searching' → oso con lupa · 'found' → ya sabe la respuesta
  const [phase, setPhase] = useState('idle')
  const [error, setError] = useState('')
  const loading = phase !== 'idle'
  const sessionId = useRef(newSessionId())
  const logRef = useRef(null)
  const greeted = useRef(false)

  useEffect(() => {
    if (greeted.current) return
    greeted.current = true
    setMessages([
      {
        role: 'bot',
        title: '¡Hola! Soy Andi 👋',
        text: '¿Cómo te puedo ayudar hoy? Puedo orientarte con dudas sobre las aplicaciones y los servicios de la Secretaría de Transformación Digital. Cuéntame qué necesitas.',
        art: WELCOME_ART,
      },
    ])
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight
  }, [messages, phase])

  async function send(text, actionId) {
    const startedAt = Date.now()
    setPhase('searching')
    setError('')
    const content = (text ?? '').trim()
    if (content) {
      setMessages((prev) => [...prev, { role: 'user', text: content }])
      setInput('')
    }
    try {
      const response = await fetch('/api/v1/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: content || '',
          session_id: sessionId.current,
          sistema: null,
          action_id: actionId || null,
        }),
      })
      const data = await response.json().catch(() => null)
      if (!response.ok) {
        throw new Error(typeof data?.detail === 'string' ? data.detail : 'Error del servidor')
      }
      // time sleep: la animación del oso buscando siempre se ve completa…
      const restante = SEARCH_MIN_MS - (Date.now() - startedAt)
      if (restante > 0) await sleep(restante)
      // …y al saber la respuesta la animación CAMBIA a "¡Listo!".
      setPhase('found')
      await sleep(FOUND_MS)
      sessionId.current = data.session_id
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
      setError(err.message || 'No se pudo enviar el mensaje')
    } finally {
      setPhase('idle')
    }
  }

  const submit = (event) => {
    event.preventDefault()
    if (!input.trim() || loading) return
    send(input, null)
  }

  const closeWidget = () => {
    // El loader del portal escucha este mensaje para plegar el iframe.
    if (window.parent && window.parent !== window) {
      window.parent.postMessage({ type: 'mdb-widget-close' }, '*')
    }
  }

  return (
    <div className="widget">
      <header className="widget-header">
        <div className="avatar">
          <img src={MASCOT} alt="" />
          <span className="online" />
        </div>
        <div className="titles">
          <div className="name-row">
            <strong>Andi</strong>
            <span className="badge">TIC</span>
          </div>
          <small>Secretaría de Transformación Digital</small>
        </div>
        <div className="header-actions">
          <span className="sistema-tag">{sistema}</span>
          <button
            type="button"
            className="collapse"
            onClick={() => {
              closeWidget()
              if (onClose) onClose()
            }}
            aria-label="Minimizar"
          >
            ▾
          </button>
        </div>
      </header>

      <div className="widget-log" ref={logRef}>
        {messages.map((m, i) =>
          m.role === 'user' ? (
            <div className="widget-row user" key={i}>
              <div className="widget-msg user">{m.text}</div>
            </div>
          ) : (
            <div className="widget-msg-group" key={i}>
              {m.art && <img className="welcome-art" src={m.art} alt="Andi" />}
              <div className="widget-row bot">
                <div className="mini-avatar">
                  <img src={MASCOT} alt="" />
                </div>
                <div className="widget-col">
                  <div className="widget-msg bot">
                    {m.title && <div className="msg-title">{m.title}</div>}
                    {m.text}
                    {m.manual && (
                      <a className="manual-link" href={m.manual} target="_blank" rel="noreferrer">
                        📄 Manual de usuario
                      </a>
                    )}
                    {m.agente && (
                      <div className="widget-agent-note">
                        ⚡ Escalaré este caso a un agente especializado.
                      </div>
                    )}
                  </div>
                  {!!m.botones?.length && (
                    <div className="widget-chips">
                      {m.botones.map((b) => (
                        <button
                          type="button"
                          className="widget-chip"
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
              </div>
            </div>
          ),
        )}

        {phase !== 'idle' && (
          <div
            className="widget-row bot"
            aria-live="polite"
            aria-label={phase === 'found' ? 'Respondiendo' : 'Andi está buscando'}
          >
            <div className={`mini-avatar search-avatar ${phase}`}>
              <img src={phase === 'found' ? MASCOT : SEARCHING_MASCOT} alt="" />
            </div>
            <div className={`search-bubble ${phase}`}>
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
          </div>
        )}

        {error && (
          <div className="widget-row bot">
            <div className="mini-avatar">
              <img src={MASCOT} alt="" />
            </div>
            <div className="widget-msg error">{error}</div>
          </div>
        )}
      </div>

      <form className="widget-input-row" onSubmit={submit}>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Escribe tu consulta para Andi…"
          aria-label="Mensaje"
          disabled={loading}
        />
        <button
          type="submit"
          className="widget-send"
          aria-label="Enviar"
          disabled={loading || !input.trim()}
        >
          <SendIcon />
        </button>
      </form>
    </div>
  )
}

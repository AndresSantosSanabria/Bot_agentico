import { useEffect, useRef, useState } from 'react'

function newSessionId() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID()
  return `w-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

export default function ChatWidget({ sistema = 'general' }) {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const sessionId = useRef(newSessionId())
  const logRef = useRef(null)
  const greeted = useRef(false)

  useEffect(() => {
    if (greeted.current) return
    greeted.current = true
    setMessages([
      {
        role: 'bot',
        title: '¡Hola, un gusto saludarte! Soy Andy 👋',
        text: '¿Cómo te puedo ayudar el día de hoy? Puedo orientarte con dudas, inquietudes o sobre el uso de las aplicaciones de la Secretaría de Transformación Digital. Cuéntame qué necesitas con tus propias palabras.',
      },
    ])
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight
  }, [messages, loading])

  async function send(text, actionId) {
    setLoading(true)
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
      setLoading(false)
    }
  }

  const submit = (event) => {
    event.preventDefault()
    if (!input.trim() || loading) return
    send(input, null)
  }

  return (
    <div className="widget">
      <header className="widget-header">
        <div className="avatar">🛟</div>
        <div className="titles">
          <strong>Andy · Mesa de Ayuda</strong>
          <small>Estoy aquí para ayudarte</small>
        </div>
        <span className="sistema-tag">{sistema}</span>
      </header>

      <div className="widget-log" ref={logRef}>
        {messages.map((m, i) =>
          m.role === 'user' ? (
            <div className="widget-msg user" key={i}>
              {m.text}
            </div>
          ) : (
            <div className="widget-msg bot" key={i}>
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
          ),
        )}

        {loading && (
          <div className="typing" aria-label="Escribiendo">
            <span />
            <span />
            <span />
          </div>
        )}

        {error && (
          <div className="widget-msg bot" style={{ color: '#b91c1c', borderColor: '#fecaca' }}>
            {error}
          </div>
        )}
      </div>

      <form className="widget-input-row" onSubmit={submit}>
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Escribe tu consulta…"
          aria-label="Mensaje"
          disabled={loading}
        />
        <button type="submit" className="widget-send" aria-label="Enviar" disabled={loading || !input.trim()}>
          ➤
        </button>
      </form>

      <footer className="widget-footer">Asistente agéntico de la mesa de ayuda</footer>
    </div>
  )
}

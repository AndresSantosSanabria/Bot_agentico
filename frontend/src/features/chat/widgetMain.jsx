import { useState } from 'react'
import { createRoot } from 'react-dom/client'
import ChatWidget from './ChatWidget.jsx'
import '../../shared/styles/widget.css'

// Punto de entrada de widget.html.
//
// - Dentro del iframe (lo inyecta widget-loader.js en el portal anfitrión):
//   el widget llena el iframe, que ya tiene la geometría compacta.
// - Solo (abierto directo en el navegador): vista previa FIEL al mockup —
//   lanzador (píldora + avatar) anclado abajo a la derecha y panel compacto
//   con la MISMA geometría que en modo embebido.
const sistema = 'general' // widget transversal: inicia en el menú global
const embedded = window.self !== window.top

if (!embedded) document.body.classList.add('widget-standalone')

function ChatIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M12 3.2c-5.4 0-9.8 3.6-9.8 8.1 0 2.4 1.3 4.6 3.4 6-.1.9-.5 2.2-1.4 3.2 1.7-.2 3.4-.9 4.6-1.7.9.2 1.8.3 2.7.3 5.4 0 9.8-3.6 9.8-8.1S17.4 3.2 12 3.2z"
        fill="#fff"
      />
    </svg>
  )
}

function StandalonePreview() {
  const [open, setOpen] = useState(false)

  return (
    <>
      {open && (
        <div className="preview-panel">
          <ChatWidget sistema={sistema} onClose={() => setOpen(false)} />
        </div>
      )}

      <div className="preview-launcher">
        {!open && (
          <div
            className="preview-pill"
            role="button"
            tabIndex={0}
            onClick={() => setOpen(true)}
            onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && setOpen(true)}
          >
            <span className="preview-dot" />
            <span>
              ¿Necesitas ayuda? Habla con <strong>Andi</strong>
            </span>
          </div>
        )}
        <button
          type="button"
          className="preview-avatar"
          aria-label={open ? 'Cerrar Mesa de Ayuda' : 'Abrir Mesa de Ayuda'}
          onClick={() => setOpen((v) => !v)}
        >
          <img src="/andi-avatar.png" alt="" />
          <span className="preview-badge">{open ? '✕' : <ChatIcon />}</span>
        </button>
      </div>
    </>
  )
}

createRoot(document.getElementById('root')).render(
  embedded ? <ChatWidget sistema={sistema} /> : <StandalonePreview />
)

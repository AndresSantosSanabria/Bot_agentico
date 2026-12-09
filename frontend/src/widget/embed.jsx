/**
 * Punto de incrustación programático del widget (para portales con bundler).
 *
 * Uso alternativo al <script src=".../widget-loader.js"> clásico:
 *
 *   import { loadWidget } from 'https://tu-dominio/embed.js'
 *   loadWidget({ sistema: 'keycloak' })
 *
 * Inyecta widget-loader.js (script clásico con estilos inline) que dibuja el
 * botón flotante y despliega el iframe aislado hacia /widget.html.
 */
export function loadWidget({ sistema = 'general', apiBase = '' } = {}) {
  if (document.getElementById('mdb-widget-root')) return

  const script = document.createElement('script')
  script.src = `${apiBase.replace(/\/$/, '')}/widget-loader.js`
  script.defer = true
  script.setAttribute('data-sistema', sistema)
  document.head.appendChild(script)
}

export default loadWidget

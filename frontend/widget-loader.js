/*
 * Mesa de Ayuda · Widget loader (script clásico, sin dependencias).
 *
 * Uso en cualquier portal externo (Keycloak, Supervisa, ...):
 *
 *   <script src="https://tu-dominio/widget-loader.js"
 *           data-sistema="supervisa" defer></script>
 *
 * - Dibuja un botón flotante con estilos INLINE (cero conflictos de CSS
 *   con el portal anfitrión).
 * - Al hacer clic despliega un <iframe> aislado hacia /widget.html,
 *   pasando data-sistema como contexto de plataforma.
 * - data-api-url es opcional: permite apuntar a otro dominio del backend.
 */
(function () {
  'use strict';

  var script = document.currentScript;
  if (!script) return;

  var sistema = script.getAttribute('data-sistema') || 'general';
  var apiUrl = script.getAttribute('data-api-url');
  var base = apiUrl || (script.src || '').replace(/\/widget-loader\.js(?:\?.*)?$/, '');
  var baseWidget = base.replace(/\/$/, '');

  if (document.getElementById('mdb-widget-root')) return;

  var Z = 2147483000;

  var root = document.createElement('div');
  root.id = 'mdb-widget-root';
  root.style.cssText =
    'position:fixed;bottom:20px;right:20px;z-index:' + Z + ';font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;';

  var button = document.createElement('button');
  button.type = 'button';
  button.setAttribute('aria-label', 'Abrir Mesa de Ayuda');
  button.textContent = '💬 Mesa de Ayuda';
  button.style.cssText =
    'border:0;border-radius:999px;padding:13px 20px;font-size:14px;font-weight:600;color:#fff;' +
    'background:linear-gradient(135deg,#2563eb,#7c3aed);cursor:pointer;box-shadow:0 8px 24px rgba(37,99,235,.35);' +
    'transition:transform .15s ease, box-shadow .15s ease;';
  button.onmouseenter = function () { button.style.transform = 'translateY(-2px)'; };
  button.onmouseleave = function () { button.style.transform = 'translateY(0)'; };

  var frame = null;
  var open = false;

  function ensureFrame() {
    if (frame) return frame;
    frame = document.createElement('iframe');
    frame.title = 'Mesa de Ayuda';
    frame.loading = 'eager';
    frame.style.cssText =
      'position:absolute;bottom:64px;right:0;width:380px;height:600px;max-height:calc(100vh - 110px);' +
      'border:0;border-radius:16px;background:#fff;box-shadow:0 18px 50px rgba(15,23,42,.30);' +
      'opacity:0;transform:translateY(10px);transition:opacity .18s ease, transform .18s ease;';
    frame.src =
      baseWidget +
      '/widget.html?sistema=' +
      encodeURIComponent(sistema) +
      '&origin=' +
      encodeURIComponent(window.location.origin);
    root.appendChild(frame);
    return frame;
  }

  function toggle() {
    open = !open;
    if (open) {
      ensureFrame();
      frame.style.display = 'block';
      // fuerza reflow para animar la entrada
      void frame.offsetHeight;
      frame.style.opacity = '1';
      frame.style.transform = 'translateY(0)';
      button.textContent = '✕ Cerrar';
    } else if (frame) {
      frame.style.opacity = '0';
      frame.style.transform = 'translateY(10px)';
      button.textContent = '💬 Mesa de Ayuda';
      window.setTimeout(function () {
        if (!open && frame) frame.style.display = 'none';
      }, 200);
    }
  }

  button.addEventListener('click', toggle);

  root.appendChild(button);
  document.body.appendChild(root);
})();

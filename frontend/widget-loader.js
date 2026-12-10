/*
 * Mesa de Ayuda · Widget loader (script clásico, sin dependencias).
 *
 * Uso en cualquier portal externo (Keycloak, Supervisa, ...):
 *
 *   <script src="https://tu-dominio/widget-loader.js"
 *           data-sistema="supervisa" defer></script>
 *
 * - Dibuja el lanzador: píldora "¿Necesitas ayuda? Habla con Andi" + avatar
 *   circular de la mascota con anillo e insignia de chat. Estilos INLINE
 *   (cero conflictos de CSS con el portal anfitrión).
 * - Al hacer clic abre un panel COMPACTO anclado en la esquina inferior
 *   derecha (no invade la página): el avatar pasa a ser el botón de cierre.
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
  var NAVY = '#0b2c47';
  var TEAL = '#1596a8';
  var RING = '#dcecf4';
  var MASCOT = baseWidget + '/andi-avatar.png';

  var CHAT_ICON =
    '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">' +
    '<path d="M12 3.2c-5.4 0-9.8 3.6-9.8 8.1 0 2.4 1.3 4.6 3.4 6-.1.9-.5 2.2-1.4 3.2 1.7-.2 3.4-.9 4.6-1.7.9.2 1.8.3 2.7.3 5.4 0 9.8-3.6 9.8-8.1S17.4 3.2 12 3.2z" fill="#fff"/>' +
    '</svg>';

  var CLOSE_ICON =
    '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" aria-hidden="true">' +
    '<path d="M6 6l12 12M18 6L6 18" stroke="#fff" stroke-width="2.6" stroke-linecap="round"/>' +
    '</svg>';

  var root = document.createElement('div');
  root.id = 'mdb-widget-root';
  root.style.cssText =
    'position:fixed;bottom:20px;right:20px;z-index:' + Z +
    ';display:flex;align-items:center;gap:12px;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;';

  /* ------------------------------------------------------------------
   * Píldora: "● ¿Necesitas ayuda? Habla con Andi"
   * ------------------------------------------------------------------ */
  var pill = document.createElement('div');
  pill.style.cssText =
    'display:flex;align-items:center;gap:10px;background:#fff;color:' + NAVY +
    ';border-radius:999px;padding:15px 26px;font-size:14.5px;line-height:1.2;white-space:nowrap;' +
    'box-shadow:0 10px 30px rgba(11,44,71,.16);cursor:pointer;user-select:none;' +
    'transition:transform .15s ease, box-shadow .15s ease;';

  var dot = document.createElement('span');
  dot.style.cssText =
    'width:9px;height:9px;border-radius:50%;background:#22c55e;flex:0 0 auto;' +
    'box-shadow:0 0 0 3px rgba(34,197,94,.18);';
  pill.appendChild(dot);

  var pillLabel = document.createElement('span');
  pillLabel.innerHTML = '¿Necesitas ayuda? Habla con <strong style="font-weight:800">Andi</strong>';
  pill.appendChild(pillLabel);

  pill.onmouseenter = function () { pill.style.transform = 'translateY(-2px)'; };
  pill.onmouseleave = function () { pill.style.transform = 'translateY(0)'; };

  /* ------------------------------------------------------------------
   * Avatar circular (72px) con anillo claro + insignia de chat
   * ------------------------------------------------------------------ */
  var button = document.createElement('button');
  button.type = 'button';
  button.setAttribute('aria-label', 'Abrir Mesa de Ayuda');
  button.style.cssText =
    'position:relative;width:72px;height:72px;border-radius:50%;border:0;padding:0;overflow:visible;' +
    'background:' + RING + ';cursor:pointer;flex:0 0 auto;' +
    'box-shadow:0 0 0 7px ' + RING + ', 0 14px 30px rgba(11,44,71,.30);' +
    'transition:transform .15s ease, box-shadow .15s ease;';

  var avatar = document.createElement('img');
  avatar.src = MASCOT;
  avatar.alt = '';
  avatar.style.cssText =
    'display:block;width:100%;height:100%;border-radius:50%;object-fit:cover;';

  var badge = document.createElement('span');
  badge.style.cssText =
    'position:absolute;top:-2px;right:-2px;width:26px;height:26px;border-radius:50%;' +
    'background:' + TEAL + ';border:2.5px solid #fff;display:flex;align-items:center;' +
    'justify-content:center;line-height:0;pointer-events:none;box-shadow:0 3px 8px rgba(11,44,71,.28);';

  button.appendChild(avatar);
  button.appendChild(badge);
  button.onmouseenter = function () { button.style.transform = 'translateY(-2px)'; };
  button.onmouseleave = function () { button.style.transform = 'translateY(0)'; };

  var frame = null;
  var open = false;

  function ensureFrame() {
    if (frame) return frame;
    frame = document.createElement('iframe');
    frame.title = 'Mesa de Ayuda';
    frame.loading = 'eager';
    // Panel compacto anclado abajo a la derecha: no invade la página.
    frame.style.cssText =
      'position:absolute;bottom:88px;right:0;' +
      'width:min(400px, calc(100vw - 32px));height:min(600px, calc(100vh - 120px));' +
      'border:0;border-radius:20px;background:#fff;box-shadow:0 24px 60px rgba(11,44,71,.34);' +
      'opacity:0;transform:translateY(12px) scale(.98);transform-origin:bottom right;' +
      'transition:opacity .18s ease, transform .18s ease;';
    frame.src =
      baseWidget +
      '/widget.html?sistema=' +
      encodeURIComponent(sistema) +
      '&origin=' +
      encodeURIComponent(window.location.origin);
    root.appendChild(frame);
    return frame;
  }

  function setOpen(next) {
    if (next === open) return;
    open = next;
    if (open) {
      ensureFrame();
      frame.style.display = 'block';
      void frame.offsetHeight; // fuerza reflow para animar la entrada
      frame.style.opacity = '1';
      frame.style.transform = 'translateY(0) scale(1)';
      badge.innerHTML = CLOSE_ICON;
      button.setAttribute('aria-label', 'Cerrar Mesa de Ayuda');
      pill.style.display = 'none';
    } else if (frame) {
      frame.style.opacity = '0';
      frame.style.transform = 'translateY(12px) scale(.98)';
      badge.innerHTML = CHAT_ICON;
      button.setAttribute('aria-label', 'Abrir Mesa de Ayuda');
      pill.style.display = 'flex';
      window.setTimeout(function () {
        if (!open && frame) frame.style.display = 'none';
      }, 200);
    }
  }

  function toggle() { setOpen(!open); }

  button.addEventListener('click', toggle);
  pill.addEventListener('click', toggle);

  // El iframe puede pedir el cierre (cabecera del chat).
  window.addEventListener('message', function (event) {
    if (event.data && event.data.type === 'mdb-widget-close') setOpen(false);
  });

  badge.innerHTML = CHAT_ICON;

  root.appendChild(pill);
  root.appendChild(button);
  document.body.appendChild(root);
})();

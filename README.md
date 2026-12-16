# Mesa de Ayuda Híbrida · Chatbot Agéntico + Panel de Control

Chatbot de mesa de ayuda institucional (**Keycloak**, **Supervisa**, **Proyecta**) con
**Orquestador Determinista en Cascada** (ahorro de tokens) y **Panel de Control Visual**,
empaquetado en un **único contenedor Docker multi-stage** junto a PostgreSQL (`pgvector`)
y Redis.

## Arquitectura (embudo de ahorro de tokens)

| Nivel | Mecanismo | Costo de tokens |
|-------|-----------|-----------------|
| **0** | Clic en botón (`action_id`) o palabra clave exacta → respuesta quemada | **0** |
| **1a** | Embedding (`text-embedding-3-small`) + similitud coseno en `pgvector` ≥ **0.85** (boost +0.04 si coincide el `sistema_activo`) → respuesta quemada | **~0 LLM** (solo embedding) |
| **1b** | Zona gris **0.72 – 0.84** → micro-clasificador con Structured Outputs (`gpt-4o-mini`, `max_tokens=100`) → `{sistema, intencion, confianza}` | **mínimo** |
| **1c** | Confianza **< 0.72** → nodo de clarificación determinista con botones rápidos | **0** |
| **2/3** | Nodos con `requiere_agente=true` → hub-and-spoke listo para sub-agentes con herramientas | bajo demanda |

La **memoria de sesión** vive en Redis con TTL de 30 min y guarda solo estado compacto
(`sistema_activo`, `nodo_actual`, `turnos`): no se reenvían historiales largos.

## Base documental RAG

Guarda documentos `PDF`, `DOCX`, `TXT` o `MD` en `data/documents/`, o cárgalos desde el
panel de administración. El sistema los fragmenta y vectoriza en `pgvector`; cuando el árbol
determinista no resuelve una consulta, el agente usa esos fragmentos como evidencia. Esto es
indexación RAG, no fine-tuning: no incluyas contraseñas, códigos MFA o datos personales.

La base de conocimiento es cerrada: el agente no tiene navegador ni herramientas web. Si los
documentos no contienen evidencia suficiente, solicita más contexto en lugar de buscar o inventar
una respuesta externa.

## Estructura

```text
.
├── Dockerfile                   # Multi-stage: Node 20 (build React) -> Python 3.11-slim (FastAPI)
├── docker-compose.yml           # Servicios: app, postgres (pgvector:pg16), redis (7-alpine)
├── requirements.txt
├── .env.example
├── backend/app/
│   ├── main.py                  # Composition root: secretos, Alembic, DB, Redis, semilla, API y estáticos
│   ├── core/                    # config.py · security.py (puro) · logging.py · session_token.py
│   ├── domain/                  # entities · value_objects · enums · schemas (extra=forbid) · errors.py · events.py · ports/ (Protocol)
│   ├── application/             # Casos de uso: turn_service · auth_service · intent_router · ai_provider · consumers (eventos)
│   ├── infrastructure/
│   │   ├── persistence/pg/      # user_repo · node_repo · intent_repo · trace_repo (una clase por agregado)
│   │   ├── persistence/redis/   # session_store.py (escritura optimista WATCH + versión)
│   │   ├── migrations/          # Alembic: única fuente de verdad del DDL
│   │   ├── ai/                  # Backends multi-proveedor: factory · openai_compatible · anthropic
│   │   ├── events/              # InMemoryEventBus (puerto EventBus del dominio)
│   │   ├── database.py · ai_configuration.py · rate_limiter.py
│   └── api/
│       ├── errors.py · middleware.py
│       └── v1/                  # dependencies.py (Depends real) · routes/{auth,chat,admin}.py
└── frontend/                    # React + Vite, JavaScript puro (.jsx) y CSS puro
    ├── index.html               # Panel de control (entrada 1)
    ├── widget.html              # Widget aislado en iframe (entrada 2)
    ├── widget-loader.js         # Script inyectable (entrada 3, copiado al build)
    ├── public/manuales/         # Manuales .pptx servidos en /manuales/*.pptx
    └── src/
        ├── features/panel/      # Panel de control (entrada index.html)
        ├── features/chat/       # Widget de chat (entrada widget.html)
        ├── shared/styles/       # CSS compartido por ambas features
        └── img/                 # Arte fuente de la mascota (recortes en public/)
```

## Sistemas y manuales de usuario

| Sistema | Flujo | Manual (descargable desde el chat) |
|---------|-------|-------------------------------------|
| `keycloak` | Acceso, contraseña, 403, consola de cuenta | — |
| `keycloak` · segundo factor | Registro QR del celular, ingreso habitual, código rechazado, bloqueo, QR no escaneable, cambio/pérdida de celular | `/manuales/manual-segundo-factor.pptx` |
| `keycloak` · firma personal | Activación de la firma electrónica, declaración de documento, constancia, casos particulares, FAQ | `/manuales/manual-firma-personal.pptx` |
| `supervisa` | Acceso, recuperación de clave, tickets | — |
| `proyecta` | Rol director: acceso, Dashboard, consulta, filtros, descarga | `/manuales/manual-proyecta-rol-director.pptx` |

Cada nodo de estos flujos **explica el procedimiento paso a paso** y enlaza su manual
`.pptx` (copiado en `frontend/public/manuales/` y servido por el propio contenedor).

En **Panel → Configuración**, un administrador puede guardar el token y configurar el
backend: URL base compatible con OpenAI, modelo de embeddings, modelo de clasificación
y modelo de guía. La guía se usa únicamente para errores con manual `.pptx` asociado y sus
seguimientos; lee extractos pertinentes y los convierte en instrucciones dentro del chat.
El enrutamiento normal mantiene sus respuestas deterministas. El token se cifra en
PostgreSQL con una clave derivada de `JWT_SECRET` y no se vuelve a mostrar en el panel.

## Proveedor de IA multi (FASE 3)

El proveedor se elige por entorno con **`AI_PROVIDER`** (sin tocar la base de datos ni
reiniciar con cambios de código); la fábrica `app/infrastructure/ai/factory.py` construye
el backend que la fachada `AIProvider` (capa `application/`) usa a través del puerto
`LLMBackend` de `domain/ports`:

| `AI_PROVIDER` | Backend | Embeddings (Nivel 1a) | JSON Schema estricto (Nivel 1b) | Notas |
|---------------|---------|----------------------|-------------------------------|-------|
| `openai` (defecto) | OpenAI-compatible (`AsyncOpenAI`) | sí | sí | Sirve también gateways con `base_url` propios (Azure, DeepSeek, LM Studio) |
| `anthropic` | Messages API nativo (`httpx`) | **no** → respaldo léxico/clarificación | no → JSON garantizado por prompt + validación de catálogo | Modelos GPT del panel se sustituyen por `ANTHROPIC_MODEL` |
| `ollama` | OpenAI-compatible (`/v1`) | sí* | no → `json_object` con reintento | `OLLAMA_BASE_URL` (en Docker: `http://host.docker.internal:11434/v1`) |

\* La columna `intenciones.embedding` es `vector(1536)`: el modelo de embeddings debe
emitir vectores de esa dimensión; si no, la fachada devuelve `None` y la cascada opera
con respaldo léxico (degradación honesta, igual que sin clave).

Sin configuración del proveedor activo (`AIProvider.enabled == False`) el sistema sigue
operativo en Nivel 0: árbol determinista, botones, keywords y nodo de clarificación.

## Eventos de dominio (FASE 4)

Los casos de uso **publican hechos inmutables** (`domain/events.py`) en un bus
(`domain/ports/events.py`) y no esperan nada de sus suscriptores: la respuesta del chat
nunca depende de que un consumidor falle. El composition root suscribe los consumidores
(`application/consumers.py`) con `InMemoryEventBus` (un proceso, aísla cada handler):

| Evento | Publicador | Consumidor(es) |
|--------|-----------|----------------|
| `TurnCompleted` | `TurnService` | `TraceConsumer` → puerto `TraceSink` (persiste `traces`; antes era una llamada directa del turno) |
| `AgentEscalationRequested` | `TurnService` (si `requiere_agente`) | `AuditLogConsumer` — gancho del hub-and-spoke de sub-agentes (Nivel 2/3) |
| `UserCreated` / `UserUpdated` / `UserDeleted` | `AuthService` | `AuditLogConsumer` (sólo nombres de campo, nunca valores) |
| `AIConfigUpdated` | `PUT /admin/configuracion/ia` | `AuditLogConsumer` — **nunca incluye la clave** (se cifra en PostgreSQL) |

`app.state` expone `events`; las rutas y casos de uso lo reciben por `Depends(...)`.
El bus es un puerto de dominio: sustituirlo por Redis pub/sub (múltiples contenedores)
no toca la capa de aplicación.

## Frontend feature-first (FASE 5)

`frontend/src/` se organiza por **features** (dominio del negocio), no por capas
técnicas:

| Ruta | Contenido |
|------|-----------|
| `features/panel/` | Panel de control (entrada `index.html`): `main.jsx` · `AdminApp.jsx` · `api.js` · `components/` (login, nodos, intenciones, IA, usuarios, simulador) |
| `features/chat/` | Widget de chat (entrada `widget.html`): `widgetMain.jsx` · `ChatWidget.jsx` |
| `shared/styles/` | CSS compartido (`admin.css`, `widget.css`) |
| `img/` | Arte fuente de la mascota (los recortes servidos viven en `public/andi-*.png`) |

Los imports **intra-feature** son relativos (`./`, `../components/`); solo los puntos de
entrada y los estilos cruzan features. `embed.jsx` se eliminó: nunca tuvo entrada en Vite
(código muerto; el inyectable real es `widget-loader.js`).

Nombre canónico de la mascota: **Andi** — píldora, saludo, placeholder, prompt del LLM,
rol del historial y nodo `bienvenida_global` sembrado en la base de datos.

## Animación de turno (widget y simulador)

Al enviar una pregunta, el indicador muestra el **oso con lupa buscando**
(`public/andi-searching.png`, recorte de `src/img/andi 3.png`) con un *time sleep*
mínimo de 1 s: aunque el backend responda antes, la animación se completa. Al
llegar la respuesta **cambia a «¡Listo!»** —el avatar normal con ✓, 450 ms— y la
burbuja de la respuesta entra con fundido (`msg-in`). El saludo muestra el arte
hero `andi-welcome.png`. Las tres poses del arte fuente son: `andi 1` (idle),
`andi 2` (pensando) y `andi 3` (buscando).

## Arranque rápido

```bash
cp .env.example .env
# OBLIGATORIO: define los dos secretos (producción rechaza los valores por defecto)
#   python -c "import secrets; print(secrets.token_urlsafe(48))"
#   -> pega el resultado en JWT_SECRET y define un SEED_ADMIN_PASSWORD propio
docker compose up --build
```

- Panel de control: **http://localhost:8000/** → `admin` / `SEED_ADMIN_PASSWORD`
- Health check: **`GET /api/v1/health`**
- Documentación OpenAPI: **http://localhost:8000/docs**

> **Producción (`ENVIRONMENT=production`, por defecto):** si `JWT_SECRET` o
> `SEED_ADMIN_PASSWORD` siguen vacíos o con el valor publicado por defecto, el
> arranque **falla** con un mensaje que incluye el comando para generar el
> secreto. Es intencionado: nunca debe ejecutarse producción con credenciales
> del repositorio. En `ENVIRONMENT=development` un `JWT_SECRET` ausente se
> sustituye por uno efímero (las sesiones se invalidan en cada reinicio).

> Sin la clave del proveedor activo (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY` o
> `AI_PROVIDER=ollama`) el sistema arranca igual: funcionan el árbol determinista, los
> botones y las palabras clave; el nivel vectorial queda en modo clarificación.

### Protecciones activas en la API

| Protección | Detalle |
|------------|---------|
| `session_id` firmado | El backend emite `<uuid>.<hmac-sha256>`; un valor manipulado se descarta y se emite uno nuevo. |
| Rate limit | `POST /api/v1/chat` → ventana deslizante en Redis (`CHAT_RATE_LIMIT` / `CHAT_RATE_WINDOW_SECONDS`), 429 con `code: rate_limited`. Si Redis cae, se permite el turno (disponibilidad > cuota). |
| `request-id` | Cabecera `X-Request-ID` en toda respuesta y campo `[request_id]` en los logs. |
| Contrato de errores | Toda respuesta de error lleva `{detail, code, request_id}`. |
| Allowlist de columnas | `_set_clause` sólo admite columnas declaradas por agregado; cualquier otra lanza error. |

## Roles (RBAC)

- **admin** — control total: flujos, intenciones, embeddings y usuarios.
- **editor** — CRUD de flujos e intenciones **solo de sus `sistemas_permitidos`**.
- **viewer** — solo lectura + simulador.

## Incrustar el widget en un portal externo

```html
<script src="https://tu-dominio/widget-loader.js"
        data-sistema="supervisa" defer></script>
```

`data-sistema` acepta `keycloak`, `supervisa` o `proyecta` por compatibilidad con
instalaciones existentes. El widget inicia siempre en contexto global e identifica
la aplicación y la intención a partir de lo que escriba la persona.

El loader dibuja un botón flotante y despliega un `iframe` aislado (sin conflictos de
CSS) que inicia una conversación general sin requerir credenciales.

## Endpoints principales

| Método | Ruta | Descripción |
|--------|------|-------------|
| POST | `/api/v1/auth/login` | Login JWT |
| GET/POST/PUT/DELETE | `/api/v1/admin/nodos` | CRUD de respuestas quemadas |
| GET/POST/PUT/DELETE | `/api/v1/admin/intenciones` | CRUD de frases ancla |
| POST | `/api/v1/admin/intenciones/sync-embeddings` | Vectoriza pendientes |
| GET | `/api/v1/admin/usuarios` | CRUD de usuarios (admin) |
| POST | `/api/v1/chat` | Orquestador en cascada |

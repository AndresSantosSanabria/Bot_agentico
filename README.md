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

## Estructura

```text
.
├── Dockerfile                   # Multi-stage: Node 20 (build React) -> Python 3.11-slim (FastAPI)
├── docker-compose.yml           # Servicios: app, postgres (pgvector:pg16), redis (7-alpine)
├── requirements.txt
├── .env.example
├── schema.sql                   # Tablas + índice HNSW + datos semilla
├── backend/app/
│   ├── main.py                  # Lifespan (DB, Redis, auto-vectorización), API y estáticos React
│   ├── core/                    # config.py (Settings) · security.py (JWT, bcrypt, RBAC)
│   ├── domain/schemas.py        # Esquemas Pydantic estrictos
│   ├── infrastructure/          # database.py · redis_session.py · vector_repository.py
│   ├── services/                # ai_provider.py · intent_router.py · orchestrator.py
│   └── api/routes/              # auth.py · chat.py · admin.py
└── frontend/                    # React + Vite, JavaScript puro (.jsx) y CSS puro
    ├── index.html               # Panel de control (entrada 1)
    ├── widget.html              # Widget aislado en iframe (entrada 2)
    ├── widget-loader.js         # Script inyectable (entrada 3, copiado al build)
    ├── public/manuales/         # Manuales .pptx servidos en /manuales/*.pptx
    └── src/{admin,widget,styles}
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
orquestador: URL base compatible con OpenAI, modelo de embeddings, modelo de clasificación
y modelo de guía. La guía se usa únicamente para errores con manual `.pptx` asociado y sus
seguimientos; lee extractos pertinentes y los convierte en instrucciones dentro del chat.
El enrutamiento normal mantiene sus respuestas deterministas. El token se cifra en
PostgreSQL con una clave derivada de `JWT_SECRET` y no se vuelve a mostrar en el panel.

## Arranque rápido

```bash
cp .env.example .env        # ajusta JWT_SECRET y OPENAI_API_KEY
docker compose up --build
```

- Panel de control: **http://localhost:8000/** → `admin` / `Admin123!`
- Health check: `GET /api/v1/health`
- Documentación OpenAPI: **http://localhost:8000/docs**

> Sin `OPENAI_API_KEY` el sistema arranca igual: funcionan el árbol determinista, los
> botones y las palabras clave; el nivel vectorial queda en modo clarificación.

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

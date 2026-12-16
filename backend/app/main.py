"""Aplicación FastAPI: lifespan (secretos, esquema, DB, Redis, semilla, IA),
API versionada en /api/v1 y servicio de los estáticos de React (panel + widget).
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.errors import register_exception_handlers
from app.api.middleware import RequestContextMiddleware
from app.api.routes import admin as admin_routes
from app.api.routes import auth as auth_routes
from app.api.routes import chat as chat_routes
from app.application.consumers import AuditLogConsumer, TraceConsumer
from app.application.ai_provider import AIProvider
from app.application.agent_service import AgentService
from app.application.knowledge_service import KnowledgeService
from app.application.intent_router import IntentRouter
from app.application.turn_service import TurnService
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.security import hash_password
from app.domain.events import (
    AIConfigUpdated,
    AgentEscalationRequested,
    TurnCompleted,
    UserCreated,
    UserDeleted,
    UserUpdated,
)
from app.domain.schemas import HealthOut
from app.infrastructure import ai_configuration
from app.infrastructure.ai import build_backend
from app.infrastructure.database import close_pool, init_pool
from app.infrastructure.events import InMemoryEventBus
from app.infrastructure.migrations.runner import upgrade_to_head
from app.infrastructure.persistence.pg import (
    PgIntentRepo,
    PgDocumentRepo,
    PgNodeRepo,
    PgTraceSink,
    PgUserRepo,
)
from app.infrastructure.persistence.redis import RedisSessionStore
from app.infrastructure.rate_limiter import SlidingWindowRateLimiter

# El logging se configura en `lifespan`, nunca como efecto secundario del import.
logger = logging.getLogger(__name__)

settings = get_settings()
STATIC_DIR = Path(settings.static_dir)


def _manuals_dir() -> Path:
    """Directorio de manuales resuelto contra el CWD salvo que sea absoluto."""
    path = Path(settings.manuals_dir)
    return path if path.is_absolute() else Path.cwd() / path


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Arranque: logging + secretos -> esquema -> pool + Redis -> semilla + IA."""
    configure_logging(settings.debug)
    settings.resolve_runtime_secrets()

    # Esquema ANTES del pool: `_init_connection` registra el codec del tipo
    # `vector` de pgvector, que sólo existe tras `CREATE EXTENSION`.
    # Alembic es la única fuente de verdad del DDL y es idempotente.
    await upgrade_to_head(settings.database_url)

    pool = await init_pool()

    sessions = RedisSessionStore()
    rate_limiter = SlidingWindowRateLimiter(
        settings.redis_url,
        limit=settings.chat_rate_limit,
        window_seconds=settings.chat_rate_window_seconds,
    )

    # --- Repositorios por agregado (adapta los puertos del dominio) ---
    users = PgUserRepo(pool)
    nodes = PgNodeRepo(pool)
    intents = PgIntentRepo(pool)
    documents = PgDocumentRepo(pool)
    traces = PgTraceSink(pool)

    # Semillas de contenido (datos, no DDL) y del administrador inicial.
    await nodes.ensure_global_conversation_nodes()
    await nodes.ensure_supervisa_login_node()
    await users.ensure_seed(
        username=settings.seed_admin_username,
        password_hash=hash_password(settings.seed_admin_password),
        nombre=settings.seed_admin_name,
    )

    ai_config = await ai_configuration.get_ai_config(pool)
    # FASE 3: backend multi-proveedor (openai | anthropic | ollama); la
    # fábrica vive en infraestructura y sólo la compone este composition root.
    ai = AIProvider(factory=build_backend)
    environment_api_key = settings.ai_environment_key
    effective_api_key = (
        environment_api_key if ai_config["usar_clave_entorno"] else ai_config["api_key"]
    )
    ai.configure(
        effective_api_key,
        base_url=ai_config["base_url"],
        embedding_model=ai_config["embedding_model"],
        intent_model=ai_config["intent_model"],
        guide_model=ai_config["guide_model"],
    )
    router = IntentRouter(
        nodes,
        intents,
        ai,
        guided_ai_enabled=ai_config["guia_diagnostico"],
    )
    knowledge = KnowledgeService(documents, ai)
    agent = AgentService(knowledge, ai)

    # --- Bus de eventos de dominio (FASE 4): hechos -> consumidores ---
    # El turno deja de persistir trazas directamente: publica `TurnCompleted`
    # y el `TraceConsumer` (suscriptor) llama al puerto `TraceSink`.
    events = InMemoryEventBus()
    events.subscribe(TurnCompleted, TraceConsumer(traces))
    audit_log = AuditLogConsumer()
    for event_type in (
        AgentEscalationRequested,
        UserCreated,
        UserUpdated,
        UserDeleted,
        AIConfigUpdated,
    ):
        events.subscribe(event_type, audit_log)

    turn_service = TurnService(nodes, sessions, router, agent, events)

    # Composition root: único escritor de `app.state` (lo leen las dependencias).
    app.state.pool = pool
    app.state.users = users
    app.state.nodes = nodes
    app.state.intents = intents
    app.state.documents = documents
    app.state.knowledge = knowledge
    app.state.events = events
    app.state.sessions = sessions
    app.state.ai = ai
    app.state.environment_api_key = environment_api_key
    app.state.router = router
    app.state.turn_service = turn_service
    app.state.rate_limiter = rate_limiter

    # Frases de inicio de sesión Keycloak para instalaciones ya inicializadas.
    login_intents_added = await router.ensure_login_intents()

    # --- Auto-vectorización inicial de frases ancla pendientes ---
    sync = await router.sync_pending_embeddings()
    document_sync = await knowledge.sync_directory()

    manuals = _manuals_dir()
    if not manuals.is_dir():
        logger.warning(
            "directorio de manuales ausente: %s | la guía IA funcionará sin extractos. "
            "Coloca los .pptx ahí (ver .gitignore y README).",
            manuals,
        )

    logger.info(
        "arranque listo | ai_enabled=%s | proveedor=%s | backend=%s | "
        "login_intents_nuevas=%s | embeddings %s (pendientes: %s) | documentos=%s",
        ai.enabled,
        ai.provider,
        ai.backend_name,
        login_intents_added,
        sync["sincronizadas"],
        sync["pendientes"],
        document_sync["documentos"],
    )

    yield

    await rate_limiter.close()
    await sessions.close()
    await close_pool()
    logger.info("apagado limpio: pool, redis y rate-limiter cerrados")


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Chatbot agéntico de mesa de ayuda con orquestador determinista en "
        "cascada (árbol -> vector -> LLM JSON -> clarificación) y panel de control."
    ),
    lifespan=lifespan,
)

# Orden deliberado (Starlette inserta con `insert(0)`: lo ÚLTIMO añadido queda
# FUERA). Añadimos primero el middleware de contexto y después CORS, para que
# CORS envuelva también las respuestas 429/500 que emite el de contexto
# (el widget se incrusta en portales de otro origen).
app.add_middleware(RequestContextMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)
register_exception_handlers(app)

# --- API versionada ---
app.include_router(auth_routes.router, prefix="/api/v1")
app.include_router(chat_routes.router, prefix="/api/v1")
app.include_router(admin_routes.router, prefix="/api/v1")


@app.get("/api/v1/health", response_model=HealthOut, tags=["sistema"])
async def health() -> HealthOut:
    """Healthcheck del contenedor (lo usa el HEALTHCHECK de Docker)."""
    return HealthOut(status="ok", ai_enabled=settings.ai_enabled)


# ======================================================================
# Estáticos de React (multi-entry: index.html + widget.html + widget-loader.js)
# ======================================================================
_assets_dir = STATIC_DIR / "assets"
if _assets_dir.is_dir():
    app.mount("/assets", StaticFiles(directory=_assets_dir), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
async def spa_and_static(full_path: str, request: Request):
    """Sirve los archivos compilados o cae al SPA del panel de control."""
    if full_path.startswith("api/"):
        return JSONResponse(
            status_code=404,
            content={
                "detail": "Endpoint no encontrado",
                "code": "not_found",
                "request_id": getattr(request.state, "request_id", None),
            },
        )

    if full_path:
        candidate = STATIC_DIR / full_path
        try:
            candidate.resolve().relative_to(STATIC_DIR.resolve())
        except ValueError:
            return JSONResponse(
                status_code=403,
                content={
                    "detail": "Ruta no permitida",
                    "code": "forbidden",
                    "request_id": getattr(request.state, "request_id", None),
                },
            )
        if candidate.is_file():
            return FileResponse(candidate)

    index_file = STATIC_DIR / "index.html"
    if index_file.is_file():
        return FileResponse(index_file)
    return JSONResponse(
        status_code=503,
        content={
            "detail": (
                "Frontend no compilado. Ejecuta 'npm run build' dentro de "
                "frontend/ o levanta el contenedor con docker compose up --build."
            ),
            "code": "frontend_not_built",
            "request_id": getattr(request.state, "request_id", None),
        },
    )

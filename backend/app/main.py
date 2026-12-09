"""Aplicación FastAPI: lifespan (DB, Redis, semilla admin, auto-vectorización),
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

from app.api.routes import admin as admin_routes
from app.api.routes import auth as auth_routes
from app.api.routes import chat as chat_routes
from app.core.config import get_settings
from app.core.security import hash_password
from app.domain.schemas import HealthOut
from app.infrastructure import vector_repository as repo
from app.infrastructure import ai_configuration
from app.infrastructure.database import close_pool, init_pool
from app.infrastructure.redis_session import SessionRepository
from app.services.ai_provider import AIProvider
from app.services.intent_router import IntentRouter
from app.services.orchestrator import Orchestrator

logging.basicConfig(
    level=logging.DEBUG if get_settings().debug else logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
)
logger = logging.getLogger("helpdesk")

settings = get_settings()
STATIC_DIR = Path(settings.static_dir)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Arranque: pool asyncpg + Redis + semilla admin + auto-vectorización inicial."""
    pool = await init_pool()
    sessions = SessionRepository()
    await ai_configuration.ensure_ai_config(pool)
    ai_config = await ai_configuration.get_ai_config(pool)
    ai = AIProvider()
    environment_api_key = settings.openai_api_key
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
    router = IntentRouter(pool, ai)
    router.guided_ai_enabled = ai_config["guia_diagnostico"]
    orchestrator = Orchestrator(pool, sessions, router)

    app.state.pool = pool
    app.state.sessions = sessions
    app.state.ai = ai
    app.state.environment_api_key = environment_api_key
    app.state.guided_ai_enabled = ai_config["guia_diagnostico"]
    app.state.router = router
    app.state.orchestrator = orchestrator

    # Actualiza los nodos generales incluso si PostgreSQL ya tenía un volumen.
    await repo.ensure_global_conversation_nodes(pool)
    await repo.ensure_supervisa_login_node(pool)

    # --- Semilla del administrador (solo si no existe) ---
    await repo.ensure_seed_user(
        pool,
        username=settings.seed_admin_username,
        password_hash=hash_password(settings.seed_admin_password),
        nombre=settings.seed_admin_name,
    )

    # Frases de inicio de sesión Keycloak para instalaciones ya inicializadas.
    login_intents_added = await router.ensure_login_intents()

    # --- Auto-vectorización inicial de frases ancla pendientes ---
    sync = await router.sync_pending_embeddings()
    logger.info(
        "arranque listo | ai_enabled=%s | login_intents_nuevas=%s | embeddings %s (pendientes: %s)",
        ai.enabled,
        login_intents_added,
        sync["sincronizadas"],
        sync["pendientes"],
    )

    yield

    await sessions.close()
    await close_pool()
    logger.info("apagado limpio: pool y redis cerrados")


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description=(
        "Chatbot agéntico de mesa de ayuda con orquestador determinista en "
        "cascada (árbol -> vector -> LLM JSON -> clarificación) y panel de control."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)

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
            status_code=404, content={"detail": "Endpoint no encontrado"}
        )

    if full_path:
        candidate = STATIC_DIR / full_path
        try:
            candidate.resolve().relative_to(STATIC_DIR.resolve())
        except ValueError:
            return JSONResponse(status_code=403, content={"detail": "Ruta no permitida"})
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
            )
        },
    )

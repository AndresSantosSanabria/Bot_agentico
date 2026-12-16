"""CRUD administrativo: nodos (respuestas quemadas), frases ancla,
sincronización de embeddings y catálogo de sistemas.

RBAC:
  - admin:  todo, todos los sistemas.
  - editor: solo sus sistemas_permitidos asignados.
  - viewer: solo lectura.
"""
from __future__ import annotations

from typing import Annotated

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, Response, UploadFile, File

from app.api.v1.dependencies import (
    get_ai_provider,
    get_current_user,
    get_environment_api_key,
    get_event_bus,
    get_intent_repo,
    get_knowledge_service,
    get_intent_router,
    get_node_repo,
    get_pool,
    require_roles,
)
from app.api.v1.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.core.security import ensure_sistema_permitido
from app.domain.entities import Intencion, Nodo, Usuario
from app.domain.enums import Rol
from app.domain.events import AIConfigUpdated
from app.domain.ports import EventBus, IntentRepo, NodeRepo
from app.domain.schemas import (
    AIConfigOut,
    AIConfigUpdate,
    IntencionCreate,
    IntencionOut,
    IntencionUpdate,
    NodoCreate,
    NodoOut,
    NodoUpdate,
    SistemasOut,
    SyncResult,
    DocumentOut,
    DocumentSyncOut,
)
from app.infrastructure import ai_configuration
from app.application.ai_provider import AIProvider
from app.application.intent_router import IntentRouter
from app.application.knowledge_service import KnowledgeService

router = APIRouter(
    prefix="/admin",
    tags=["administración"],
    dependencies=[Depends(get_current_user)],
)

WRITE_ROLES = ("admin", "editor")

NodesDep = Annotated[NodeRepo, Depends(get_node_repo)]
IntentsDep = Annotated[IntentRepo, Depends(get_intent_repo)]
PoolDep = Annotated[asyncpg.Pool, Depends(get_pool)]
AIDep = Annotated[AIProvider, Depends(get_ai_provider)]
RouterDep = Annotated[IntentRouter, Depends(get_intent_router)]
KnowledgeDep = Annotated[KnowledgeService, Depends(get_knowledge_service)]
CurrentUser = Annotated[Usuario, Depends(get_current_user)]
WriteUser = Annotated[Usuario, Depends(require_roles(*WRITE_ROLES))]
AdminUser = Annotated[Usuario, Depends(require_roles("admin"))]


def _visible_sistemas(user: Usuario) -> list[str] | None:
    """Alcance de lectura por rol: admin y viewer ven todo; editor solo los suyos."""
    if user.rol is Rol.EDITOR:
        return list(user.sistemas_permitidos or [])
    return None


def _nodo_out(node: Nodo) -> NodoOut:
    return NodoOut(**node.model_dump())


def _intencion_out(item: Intencion) -> IntencionOut:
    return IntencionOut(
        id=str(item.id),
        texto=item.texto,
        sistema=item.sistema,
        tipo_intencion=item.tipo_intencion.value,
        nodo_destino_id=item.nodo_destino_id,
        tiene_embedding=bool(item.tiene_embedding),
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


async def _validar_botones(nodes: NodeRepo, botones: list, origen_id: str) -> None:
    """Valida la botonera de un nodo antes de persistirla.

    - Un botón no puede apuntar al propio nodo (evita bucles infinitos).
    - Un botón no puede apuntar a un nodo inexistente (evita flujo colgado).

    Acepta objetos Pydantic (payload sin serializar) y dicts (model_dump).
    Se resuelven los destinos en una sola consulta.
    """
    destinos: dict[str, str] = {}  # id destino -> label (para el mensaje)
    for boton in botones or []:
        if isinstance(boton, dict):
            next_id = boton.get("next_node_id")
            label = boton.get("label", "")
        else:
            next_id = getattr(boton, "next_node_id", None)
            label = getattr(boton, "label", "")
        if not next_id:
            continue
        if next_id == origen_id:
            raise HTTPException(
                status_code=422,
                detail=f"El boton '{label}' apunta al mismo nodo '{origen_id}'",
            )
        destinos[str(next_id)] = str(label)

    if not destinos:
        return
    existentes = await nodes.existing_ids(list(destinos))
    for node_id, label in destinos.items():
        if node_id not in existentes:
            raise HTTPException(
                status_code=422,
                detail=f"El boton '{label}' apunta a un nodo inexistente '{node_id}'",
            )


# ======================================================================
# Nodos (respuestas quemadas · Nivel 0)
# ======================================================================
@router.get("/nodos", response_model=list[NodoOut])
async def list_nodos(
    nodes: NodesDep,
    response: Response,
    user: CurrentUser,
    sistema: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(default=0, ge=0),
) -> list[NodoOut]:
    alcance = _visible_sistemas(user)
    rows = await nodes.list(sistema=sistema, sistemas=alcance, limit=limit, offset=offset)
    response.headers["X-Total-Count"] = str(
        await nodes.count(sistema=sistema, sistemas=alcance)
    )
    response.headers["X-Limit"] = str(limit)
    response.headers["X-Offset"] = str(offset)
    return [_nodo_out(r) for r in rows]


@router.get("/nodos/{node_id}", response_model=NodoOut)
async def get_nodo(node_id: str, nodes: NodesDep) -> NodoOut:
    node = await nodes.get(node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="Nodo no encontrado")
    return _nodo_out(node)


@router.post("/nodos", response_model=NodoOut, status_code=201)
async def create_nodo(payload: NodoCreate, nodes: NodesDep, user: WriteUser) -> NodoOut:
    ensure_sistema_permitido(user, payload.sistema)
    if await nodes.get(payload.id):
        raise HTTPException(
            status_code=409, detail=f"Ya existe un nodo con id '{payload.id}'"
        )
    await _validar_botones(nodes, payload.botones, payload.id)
    return _nodo_out(await nodes.create(payload.model_dump()))


@router.put("/nodos/{node_id}", response_model=NodoOut)
async def update_nodo(
    node_id: str,
    payload: NodoUpdate,
    nodes: NodesDep,
    user: WriteUser,
) -> NodoOut:
    existing = await nodes.get(node_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Nodo no encontrado")
    ensure_sistema_permitido(user, payload.sistema or existing.sistema)

    fields = payload.model_dump(exclude_unset=True)
    if "botones" in fields:
        await _validar_botones(nodes, fields["botones"], node_id)
    updated = await nodes.update(node_id, fields)
    if updated is None:
        raise HTTPException(status_code=404, detail="Nodo no encontrado")
    return _nodo_out(updated)


@router.delete("/nodos/{node_id}", status_code=204)
async def delete_nodo(
    node_id: str,
    nodes: NodesDep,
    user: WriteUser,
) -> None:
    existing = await nodes.get(node_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Nodo no encontrado")
    ensure_sistema_permitido(user, existing.sistema)
    if existing.es_clarificacion:
        raise HTTPException(
            status_code=400, detail="No se puede eliminar un nodo de clarificación"
        )
    referencias = await nodes.referencing(node_id)
    if referencias:
        raise HTTPException(
            status_code=409,
            detail=(
                f"El nodo '{node_id}' es el destino de botones en: "
                f"{', '.join(referencias)}. Quita esos botones antes de eliminarlo."
            ),
        )
    await nodes.delete(node_id)


# ======================================================================
# Intenciones / frases ancla (Nivel 1)
# ======================================================================
@router.get("/intenciones", response_model=list[IntencionOut])
async def list_intenciones(
    intents: IntentsDep,
    response: Response,
    user: CurrentUser,
    sistema: str | None = Query(default=None),
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(default=0, ge=0),
) -> list[IntencionOut]:
    alcance = _visible_sistemas(user)
    rows = await intents.list(sistema=sistema, sistemas=alcance, limit=limit, offset=offset)
    response.headers["X-Total-Count"] = str(
        await intents.count(sistema=sistema, sistemas=alcance)
    )
    response.headers["X-Limit"] = str(limit)
    response.headers["X-Offset"] = str(offset)
    return [_intencion_out(r) for r in rows]


@router.post("/intenciones", response_model=IntencionOut, status_code=201)
async def create_intencion(
    payload: IntencionCreate,
    nodes: NodesDep,
    intents: IntentsDep,
    user: WriteUser,
) -> IntencionOut:
    ensure_sistema_permitido(user, payload.sistema)
    if not await nodes.get(payload.nodo_destino_id):
        raise HTTPException(status_code=404, detail="El nodo destino no existe")
    return _intencion_out(await intents.create(payload.model_dump()))


@router.put("/intenciones/{intencion_id}", response_model=IntencionOut)
async def update_intencion(
    intencion_id: str,
    payload: IntencionUpdate,
    nodes: NodesDep,
    intents: IntentsDep,
    user: WriteUser,
) -> IntencionOut:
    existing = await intents.get(intencion_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Intención no encontrada")
    ensure_sistema_permitido(user, payload.sistema or existing.sistema)

    fields = payload.model_dump(exclude_unset=True)
    destino = fields.get("nodo_destino_id") or existing.nodo_destino_id
    if not await nodes.get(destino):
        raise HTTPException(status_code=404, detail="El nodo destino no existe")

    updated = await intents.update(intencion_id, fields)
    if updated is None:
        raise HTTPException(status_code=404, detail="Intención no encontrada")
    return _intencion_out(updated)


@router.delete("/intenciones/{intencion_id}", status_code=204)
async def delete_intencion(
    intencion_id: str,
    intents: IntentsDep,
    user: WriteUser,
) -> None:
    existing = await intents.get(intencion_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Intención no encontrada")
    ensure_sistema_permitido(user, existing.sistema)
    await intents.delete(intencion_id)


@router.post("/intenciones/sync-embeddings", response_model=SyncResult)
async def sync_embeddings(
    router_service: RouterDep,
    user: WriteUser,
) -> SyncResult:
    """Vectoriza en lote las frases ancla pendientes (embedding NULL)."""
    return SyncResult(**await router_service.sync_pending_embeddings())


# ======================================================================
# Base documental RAG / herramienta del agente
# ======================================================================
@router.get("/documentos", response_model=list[DocumentOut])
async def list_documentos(knowledge: KnowledgeDep, user: AdminUser) -> list[DocumentOut]:
    return [DocumentOut(**row) for row in await knowledge.documents.list_documents()]


@router.post("/documentos", response_model=DocumentSyncOut, status_code=201)
async def upload_documento(
    knowledge: KnowledgeDep, user: AdminUser, file: UploadFile = File(...)
) -> DocumentSyncOut:
    try:
        chunks = await knowledge.ingest_file(file.filename or "", await file.read())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    sync = await knowledge.sync_embeddings()
    return DocumentSyncOut(documentos=1, detalle=f"{chunks} fragmentos: {sync['detalle']}", **{k: sync[k] for k in ('sincronizadas', 'pendientes')})


@router.post("/documentos/sync-embeddings", response_model=DocumentSyncOut)
async def sync_documentos(knowledge: KnowledgeDep, user: AdminUser) -> DocumentSyncOut:
    result = await knowledge.sync_embeddings()
    return DocumentSyncOut(documentos=len(await knowledge.documents.list_documents()), **result)


@router.post("/documentos/indexar-carpeta", response_model=DocumentSyncOut)
async def indexar_carpeta_documentos(knowledge: KnowledgeDep, user: AdminUser) -> DocumentSyncOut:
    return DocumentSyncOut(**await knowledge.sync_directory())


# ======================================================================
# Configuración de IA
# ======================================================================
@router.get("/configuracion/ia", response_model=AIConfigOut)
async def get_ia_config(pool: PoolDep, ai: AIDep, user: AdminUser) -> AIConfigOut:
    config = await ai_configuration.get_ai_config(pool)
    return AIConfigOut(
        tiene_token=config["tiene_token"] or (config["usar_clave_entorno"] and ai.enabled),
        guia_diagnostico=config["guia_diagnostico"],
        base_url=config["base_url"],
        embedding_model=config["embedding_model"],
        intent_model=config["intent_model"],
        guide_model=config["guide_model"],
    )


@router.put("/configuracion/ia", response_model=AIConfigOut)
async def update_ia_config(
    payload: AIConfigUpdate,
    pool: PoolDep,
    ai: AIDep,
    router_service: RouterDep,
    environment_api_key: Annotated[str, Depends(get_environment_api_key)],
    bus: Annotated[EventBus, Depends(get_event_bus)],
    user: AdminUser,
) -> AIConfigOut:
    if payload.api_key and len(payload.api_key.strip()) < 20:
        raise HTTPException(status_code=422, detail="El token parece incompleto")
    config = await ai_configuration.save_ai_config(
        pool,
        api_key=payload.api_key,
        clear_token=payload.clear_token,
        guia_diagnostico=payload.guia_diagnostico,
        base_url=payload.base_url.rstrip("/"),
        embedding_model=payload.embedding_model,
        intent_model=payload.intent_model,
        guide_model=payload.guide_model,
    )
    effective_key = (
        environment_api_key if config["usar_clave_entorno"] else config["api_key"]
    )
    ai.configure(
        effective_key,
        base_url=config["base_url"],
        embedding_model=config["embedding_model"],
        intent_model=config["intent_model"],
        guide_model=config["guide_model"],
    )
    # Única fuente de verdad del flag: el atributo del router.
    router_service.guided_ai_enabled = config["guia_diagnostico"]
    # Hecho de dominio (FASE 4): NUNCA incluye la clave cifrada.
    await bus.publish(
        AIConfigUpdated(
            usar_clave_entorno=config["usar_clave_entorno"],
            base_url=config["base_url"],
            embedding_model=config["embedding_model"],
            intent_model=config["intent_model"],
            guide_model=config["guide_model"],
            guia_diagnostico=config["guia_diagnostico"],
        )
    )
    return AIConfigOut(
        tiene_token=config["tiene_token"] or (config["usar_clave_entorno"] and ai.enabled),
        guia_diagnostico=config["guia_diagnostico"],
        base_url=config["base_url"],
        embedding_model=config["embedding_model"],
        intent_model=config["intent_model"],
        guide_model=config["guide_model"],
    )


# ======================================================================
# Catálogo de sistemas
# ======================================================================
@router.get("/sistemas", response_model=SistemasOut)
async def list_sistemas(nodes: NodesDep, user: CurrentUser) -> SistemasOut:
    sistemas = await nodes.systems()
    permitidos = _visible_sistemas(user)
    if permitidos is not None:
        sistemas = [s for s in sistemas if s in permitidos]
    return SistemasOut(sistemas=sistemas)

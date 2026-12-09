"""CRUD administrativo: nodos (respuestas quemadas), frases ancla,
sincronización de embeddings y catálogo de sistemas.

RBAC:
  - admin:  todo, todos los sistemas.
  - editor: solo sus sistemas_permitidos asignados.
  - viewer: solo lectura.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.core.security import ensure_sistema_permitido, get_current_user, require_roles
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
)
from app.infrastructure import vector_repository as repo
from app.infrastructure import ai_configuration

router = APIRouter(
    prefix="/admin",
    tags=["administración"],
    dependencies=[Depends(get_current_user)],
)

WRITE_ROLES = ("admin", "editor")


def _visible_sistemas(user: dict) -> list[str] | None:
    """Alcance de lectura por rol: admin y viewer ven todo; editor solo los suyos."""
    if user["rol"] == "editor":
        return list(user.get("sistemas_permitidos") or [])
    return None


def _nodo_out(row: dict) -> NodoOut:
    return NodoOut(**row)


def _intencion_out(row: dict) -> IntencionOut:
    # asyncpg devuelve UUID como uuid.UUID; Pydantic exige str.
    return IntencionOut(
        **{
            **row,
            "id": str(row["id"]),
            "tiene_embedding": bool(row.get("tiene_embedding")),
        }
    )


# ======================================================================
# Nodos (respuestas quemadas · Nivel 0)
# ======================================================================
@router.get("/nodos", response_model=list[NodoOut])
async def list_nodos(
    request: Request,
    sistema: str | None = Query(default=None),
    user: dict = Depends(get_current_user),
) -> list[NodoOut]:
    rows = await repo.list_nodos(
        request.app.state.pool,
        sistema=sistema,
        sistemas=_visible_sistemas(user),
    )
    return [_nodo_out(r) for r in rows]


@router.get("/nodos/{node_id}", response_model=NodoOut)
async def get_nodo(node_id: str, request: Request) -> NodoOut:
    row = await repo.get_nodo(request.app.state.pool, node_id)
    if not row:
        raise HTTPException(status_code=404, detail="Nodo no encontrado")
    return _nodo_out(row)


@router.post("/nodos", response_model=NodoOut, status_code=201)
async def create_nodo(
    payload: NodoCreate,
    request: Request,
    user: dict = Depends(require_roles(*WRITE_ROLES)),
) -> NodoOut:
    ensure_sistema_permitido(user, payload.sistema)
    pool = request.app.state.pool
    if await repo.get_nodo(pool, payload.id):
        raise HTTPException(status_code=409, detail=f"Ya existe un nodo con id '{payload.id}'")
    _validar_botones(payload.botones, payload.id)
    row = await repo.create_nodo(pool, payload.model_dump())
    return _nodo_out(row)


@router.put("/nodos/{node_id}", response_model=NodoOut)
async def update_nodo(
    node_id: str,
    payload: NodoUpdate,
    request: Request,
    user: dict = Depends(require_roles(*WRITE_ROLES)),
) -> NodoOut:
    pool = request.app.state.pool
    existing = await repo.get_nodo(pool, node_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Nodo no encontrado")
    ensure_sistema_permitido(user, payload.sistema or existing["sistema"])

    fields = payload.model_dump(exclude_unset=True)
    if "botones" in fields:
        _validar_botones(fields["botones"], node_id)
    row = await repo.update_nodo(pool, node_id, fields)
    if not row:
        raise HTTPException(status_code=404, detail="Nodo no encontrado")
    return _nodo_out(row)


@router.delete("/nodos/{node_id}", status_code=204)
async def delete_nodo(
    node_id: str,
    request: Request,
    user: dict = Depends(require_roles(*WRITE_ROLES)),
) -> None:
    pool = request.app.state.pool
    existing = await repo.get_nodo(pool, node_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Nodo no encontrado")
    ensure_sistema_permitido(user, existing["sistema"])
    if existing.get("es_clarificacion"):
        raise HTTPException(status_code=400, detail="No se puede eliminar un nodo de clarificación")
    await repo.delete_nodo(pool, node_id)


def _validar_botones(botones: list, origen_id: str) -> None:
    """Evita bucles infinitos: un botón no puede apuntar al propio nodo.

    Acepta objetos Pydantic (payload sin serializar) y dicts (model_dump).
    """
    for boton in botones or []:
        if isinstance(boton, dict):
            next_id = boton.get("next_node_id")
            label = boton.get("label", "")
        else:
            next_id = getattr(boton, "next_node_id", None)
            label = getattr(boton, "label", "")
        if next_id == origen_id:
            raise HTTPException(
                status_code=422,
                detail=f"El boton '{label}' apunta al mismo nodo '{origen_id}'",
            )


# ======================================================================
# Intenciones / frases ancla (Nivel 1)
# ======================================================================
@router.get("/intenciones", response_model=list[IntencionOut])
async def list_intenciones(
    request: Request,
    sistema: str | None = Query(default=None),
    user: dict = Depends(get_current_user),
) -> list[IntencionOut]:
    rows = await repo.list_intenciones(
        request.app.state.pool,
        sistema=sistema,
        sistemas=_visible_sistemas(user),
    )
    return [_intencion_out(r) for r in rows]


@router.post("/intenciones", response_model=IntencionOut, status_code=201)
async def create_intencion(
    payload: IntencionCreate,
    request: Request,
    user: dict = Depends(require_roles(*WRITE_ROLES)),
) -> IntencionOut:
    ensure_sistema_permitido(user, payload.sistema)
    pool = request.app.state.pool
    if not await repo.get_nodo(pool, payload.nodo_destino_id):
        raise HTTPException(status_code=404, detail="El nodo destino no existe")
    row = await repo.create_intencion(pool, payload.model_dump())
    return _intencion_out(row)


@router.put("/intenciones/{intencion_id}", response_model=IntencionOut)
async def update_intencion(
    intencion_id: str,
    payload: IntencionUpdate,
    request: Request,
    user: dict = Depends(require_roles(*WRITE_ROLES)),
) -> IntencionOut:
    pool = request.app.state.pool
    existing = await repo.get_intencion(pool, intencion_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Intención no encontrada")
    ensure_sistema_permitido(user, payload.sistema or existing.get("sistema"))

    fields = payload.model_dump(exclude_unset=True)
    destino = fields.get("nodo_destino_id") or existing["nodo_destino_id"]
    if not await repo.get_nodo(pool, destino):
        raise HTTPException(status_code=404, detail="El nodo destino no existe")

    row = await repo.update_intencion(pool, intencion_id, fields)
    if not row:
        raise HTTPException(status_code=404, detail="Intención no encontrada")
    return _intencion_out(row)


@router.delete("/intenciones/{intencion_id}", status_code=204)
async def delete_intencion(
    intencion_id: str,
    request: Request,
    user: dict = Depends(require_roles(*WRITE_ROLES)),
) -> None:
    pool = request.app.state.pool
    existing = await repo.get_intencion(pool, intencion_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Intención no encontrada")
    ensure_sistema_permitido(user, existing.get("sistema"))
    await repo.delete_intencion(pool, intencion_id)


@router.post("/intenciones/sync-embeddings", response_model=SyncResult)
async def sync_embeddings(
    request: Request,
    user: dict = Depends(require_roles(*WRITE_ROLES)),
) -> SyncResult:
    """Vectoriza en lote las frases ancla pendientes (embedding NULL)."""
    router_service = request.app.state.router
    result = await router_service.sync_pending_embeddings()
    return SyncResult(**result)


# ======================================================================
# Catálogo de sistemas
# ======================================================================
@router.get("/configuracion/ia", response_model=AIConfigOut)
async def get_ia_config(
    request: Request,
    user: dict = Depends(require_roles("admin")),
) -> AIConfigOut:
    config = await ai_configuration.get_ai_config(request.app.state.pool)
    config["tiene_token"] = config["tiene_token"] or (
        config["usar_clave_entorno"] and request.app.state.ai.enabled
    )
    return AIConfigOut(
        tiene_token=config["tiene_token"],
        guia_diagnostico=config["guia_diagnostico"],
        base_url=config["base_url"],
        embedding_model=config["embedding_model"],
        intent_model=config["intent_model"],
        guide_model=config["guide_model"],
    )


@router.put("/configuracion/ia", response_model=AIConfigOut)
async def update_ia_config(
    payload: AIConfigUpdate,
    request: Request,
    user: dict = Depends(require_roles("admin")),
) -> AIConfigOut:
    if payload.api_key and len(payload.api_key.strip()) < 20:
        raise HTTPException(status_code=422, detail="El token parece incompleto")
    config = await ai_configuration.save_ai_config(
        request.app.state.pool,
        api_key=payload.api_key,
        clear_token=payload.clear_token,
        guia_diagnostico=payload.guia_diagnostico,
        base_url=payload.base_url.rstrip("/"),
        embedding_model=payload.embedding_model,
        intent_model=payload.intent_model,
        guide_model=payload.guide_model,
    )
    effective_key = (
        request.app.state.environment_api_key
        if config["usar_clave_entorno"]
        else config["api_key"]
    )
    request.app.state.ai.configure(
        effective_key,
        base_url=config["base_url"],
        embedding_model=config["embedding_model"],
        intent_model=config["intent_model"],
        guide_model=config["guide_model"],
    )
    request.app.state.guided_ai_enabled = config["guia_diagnostico"]
    request.app.state.router.guided_ai_enabled = config["guia_diagnostico"]
    config["tiene_token"] = config["tiene_token"] or (
        config["usar_clave_entorno"] and request.app.state.ai.enabled
    )
    return AIConfigOut(
        tiene_token=config["tiene_token"],
        guia_diagnostico=config["guia_diagnostico"],
        base_url=config["base_url"],
        embedding_model=config["embedding_model"],
        intent_model=config["intent_model"],
        guide_model=config["guide_model"],
    )


@router.get("/sistemas", response_model=SistemasOut)
async def list_sistemas(
    request: Request,
    user: dict = Depends(get_current_user),
) -> SistemasOut:
    sistemas = await repo.list_sistemas(request.app.state.pool)
    permitidos = _visible_sistemas(user)
    if permitidos is not None:
        sistemas = [s for s in sistemas if s in permitidos]
    return SistemasOut(sistemas=sistemas)

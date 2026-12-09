"""Endpoints de autenticación JWT y gestión de usuarios/permisos (RBAC)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status

from app.core.security import (
    get_current_user,
    hash_password,
    require_roles,
    verify_password,
    create_access_token,
)
from app.domain.schemas import (
    LoginRequest,
    TokenResponse,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.infrastructure import vector_repository as repo

router = APIRouter(prefix="/auth", tags=["autenticación"])


def _user_out(user: dict) -> UserOut:
    return UserOut(
        id=str(user["id"]),
        username=user["username"],
        nombre=user.get("nombre") or "",
        rol=user["rol"],
        sistemas_permitidos=list(user.get("sistemas_permitidos") or []),
        activo=bool(user.get("activo", True)),
    )


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, request: Request) -> TokenResponse:
    """Valida credenciales y emite un JWT con rol para el panel."""
    pool = request.app.state.pool
    user = await repo.get_user_by_username(pool, payload.username)
    if not user or not user.get("activo") or not verify_password(
        payload.password, user["password_hash"]
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Credenciales incorrectas",
        )
    return TokenResponse(
        access_token=create_access_token(user),
        user=_user_out(user),
    )


@router.get("/me", response_model=UserOut)
async def me(user: dict = Depends(get_current_user)) -> UserOut:
    """Devuelve el usuario autenticado del token actual."""
    return _user_out(user)


# ======================================================================
# CRUD de usuarios (solo admin)
# ======================================================================
@router.get("/usuarios", response_model=list[UserOut], dependencies=[Depends(require_roles("admin"))])
async def list_users(request: Request) -> list[UserOut]:
    users = await repo.list_users(request.app.state.pool)
    return [_user_out(u) for u in users]


@router.post(
    "/usuarios",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles("admin"))],
)
async def create_user(payload: UserCreate, request: Request) -> UserOut:
    pool = request.app.state.pool
    if await repo.get_user_by_username(pool, payload.username):
        raise HTTPException(status_code=409, detail="El usuario ya existe")
    user = await repo.create_user(
        pool,
        username=payload.username,
        password_hash=hash_password(payload.password),
        nombre=payload.nombre,
        rol=payload.rol,
        sistemas_permitidos=payload.sistemas_permitidos,
    )
    return _user_out(user)


@router.put("/usuarios/{user_id}", response_model=UserOut)
async def update_user(
    user_id: str,
    payload: UserUpdate,
    request: Request,
    admin: dict = Depends(require_roles("admin")),
) -> UserOut:
    pool = request.app.state.pool
    existing = await repo.get_user_by_id(pool, user_id)
    if not existing or not existing.get("activo"):
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    fields = payload.model_dump(exclude_unset=True)

    # Protecciones: no auto-desactivarse ni perder el rol admin propio
    if str(existing["id"]) == str(admin["id"]):
        if fields.get("activo") is False:
            raise HTTPException(status_code=400, detail="No puedes desactivarte a ti mismo")
        if fields.get("rol") and fields["rol"] != "admin":
            raise HTTPException(status_code=400, detail="No puedes cambiar tu propio rol")

    if fields.get("password"):
        fields["password_hash"] = hash_password(fields.pop("password"))

    updated = await repo.update_user(pool, user_id, fields)
    if not updated:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return _user_out(updated)


@router.delete("/usuarios/{user_id}", response_model=UserOut)
async def delete_user(
    user_id: str,
    request: Request,
    admin: dict = Depends(require_roles("admin")),
) -> UserOut:
    pool = request.app.state.pool
    existing = await repo.get_user_by_id(pool, user_id)
    if not existing or not existing.get("activo"):
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if str(existing["id"]) == str(admin["id"]):
        raise HTTPException(status_code=400, detail="No puedes eliminarte a ti mismo")

    deleted = await repo.soft_delete_user(pool, user_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return _user_out(deleted)

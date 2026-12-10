"""Endpoints de autenticación JWT y gestión de usuarios/permisos (RBAC).

La lógica de negocio (credenciales, duplicados, autoprotecciones) vive en
el caso de uso `AuthService` (FASE 3); aquí sólo hay traducción HTTP.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app.api.v1.dependencies import (
    CurrentUser,
    get_auth_service,
    get_user_repo,
    require_roles,
)
from app.api.v1.pagination import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.application.auth_service import (
    AuthService,
    DuplicateUserError,
    ForbiddenSelfAction,
    InvalidCredentialsError,
    UserNotFoundError,
)
from app.domain.entities import Usuario
from app.domain.ports import UserRepo
from app.domain.schemas import (
    LoginRequest,
    TokenResponse,
    UserCreate,
    UserOut,
    UserUpdate,
)

router = APIRouter(prefix="/auth", tags=["autenticación"])

UsersDep = Annotated[UserRepo, Depends(get_user_repo)]
AuthDep = Annotated[AuthService, Depends(get_auth_service)]


def _http_error(exc: Exception) -> HTTPException:
    """Traduce los errores del caso de uso a su estado HTTP."""
    if isinstance(exc, InvalidCredentialsError):
        return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc))
    if isinstance(exc, DuplicateUserError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, UserNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, ForbiddenSelfAction):
        return HTTPException(status_code=400, detail=str(exc))
    raise exc  # pragma: no cover - errores no mapeados suben tal cual


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, auth: AuthDep) -> TokenResponse:
    """Valida credenciales y emite un JWT con rol para el panel."""
    try:
        return await auth.login(payload)
    except InvalidCredentialsError as exc:
        raise _http_error(exc) from exc


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    """Devuelve el usuario autenticado del token actual."""
    return AuthService.user_out(user)


# ======================================================================
# CRUD de usuarios (solo admin)
# ======================================================================
@router.get(
    "/usuarios",
    response_model=list[UserOut],
    dependencies=[Depends(require_roles("admin"))],
)
async def list_users(
    users: UsersDep,
    response: Response,
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(default=0, ge=0),
) -> list[UserOut]:
    rows = await users.list(limit=limit, offset=offset)
    response.headers["X-Total-Count"] = str(await users.count())
    response.headers["X-Limit"] = str(limit)
    response.headers["X-Offset"] = str(offset)
    return [AuthService.user_out(u) for u in rows]


@router.post(
    "/usuarios",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles("admin"))],
)
async def create_user(payload: UserCreate, auth: AuthDep) -> UserOut:
    try:
        return await auth.create_user(payload)
    except DuplicateUserError as exc:
        raise _http_error(exc) from exc


@router.put("/usuarios/{user_id}", response_model=UserOut)
async def update_user(
    user_id: str,
    payload: UserUpdate,
    auth: AuthDep,
    admin: Annotated[Usuario, Depends(require_roles("admin"))],
) -> UserOut:
    try:
        return await auth.update_user(user_id, payload, admin)
    except (UserNotFoundError, ForbiddenSelfAction) as exc:
        raise _http_error(exc) from exc


@router.delete("/usuarios/{user_id}", response_model=UserOut)
async def delete_user(
    user_id: str,
    auth: AuthDep,
    admin: Annotated[Usuario, Depends(require_roles("admin"))],
) -> UserOut:
    try:
        return await auth.delete_user(user_id, admin)
    except (UserNotFoundError, ForbiddenSelfAction) as exc:
        raise _http_error(exc) from exc

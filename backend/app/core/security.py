"""Autenticación JWT, hashing bcrypt y control de acceso por rol y sistema (RBAC)."""
from __future__ import annotations

import datetime as dt

import bcrypt
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import get_settings
from app.infrastructure import vector_repository as repo

_bearer = HTTPBearer(auto_error=False)


# ----------------------------------------------------------------------
# Contraseñas (bcrypt)
# ----------------------------------------------------------------------
def hash_password(password: str) -> str:
    """Genera un hash bcrypt con coste 12."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Compara en texto plano contra el hash bcrypt almacenado."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False


# ----------------------------------------------------------------------
# JWT
# ----------------------------------------------------------------------
def create_access_token(user: dict) -> str:
    """Emite un JWT firmado con sub, username, rol y expiración configurable."""
    settings = get_settings()
    now = dt.datetime.now(dt.timezone.utc)
    payload = {
        "sub": str(user["id"]),
        "username": user["username"],
        "rol": user["rol"],
        "iat": int(now.timestamp()),
        "exp": int((now + dt.timedelta(minutes=settings.jwt_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict:
    """Decodifica y valida la firma/expiración del JWT. Lanza PyJWTError."""
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])


# ----------------------------------------------------------------------
# Dependencias FastAPI
# ----------------------------------------------------------------------
async def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict:
    """Resuelve el usuario activo a partir del header Authorization: Bearer <jwt>."""
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de acceso no proporcionado",
        )
    try:
        payload = decode_token(credentials.credentials)
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token invalido o expirado",
        )

    user = await repo.get_user_by_id(request.app.state.pool, payload.get("sub", ""))
    if not user or not user.get("activo"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario inexistente o desactivado",
        )
    return user


def require_roles(*roles: str):
    """Factory de dependencias: restringe el endpoint a los roles indicados."""

    async def dependency(user: dict = Depends(get_current_user)) -> dict:
        if user["rol"] not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Rol '{user['rol']}' sin permisos para esta operacion",
            )
        return user

    return dependency


def ensure_sistema_permitido(user: dict, sistema: str | None) -> None:
    """Valida RBAC por plataforma.

    - admin:   accede a todos los sistemas.
    - editor:  solo sus sistemas_permitidos asignados (nunca el ámbito global).
    - viewer:  sin permisos de escritura.
    """
    rol = user["rol"]
    if rol == "admin":
        return
    if rol == "editor":
        permitidos = user.get("sistemas_permitidos") or []
        if sistema and sistema in permitidos:
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El sistema solicitado no esta asignado a tu usuario",
        )
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="El rol viewer no puede modificar contenido",
    )

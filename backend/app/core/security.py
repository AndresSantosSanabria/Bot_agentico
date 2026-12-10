"""Autenticación JWT, hashing bcrypt y reglas RBAC (rol + sistema).

Sólo lógica pura: recibe `Usuario` ya resuelto. El acceso a BD vive en los
reposititorios y la resolución HTTP en `app/api/v1/dependencies.py`.
"""
from __future__ import annotations

import datetime as dt

import bcrypt
import jwt
from fastapi import HTTPException, status

from app.core.config import get_settings
from app.domain.entities import Usuario
from app.domain.enums import Rol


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
def create_access_token(user: Usuario) -> str:
    """Emite un JWT firmado con sub, username, rol y expiración configurable."""
    settings = get_settings()
    now = dt.datetime.now(dt.timezone.utc)
    payload = {
        "sub": str(user.id),
        "username": user.username,
        "rol": user.rol.value,
        "iat": int(now.timestamp()),
        "exp": int((now + dt.timedelta(minutes=settings.jwt_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict:
    """Decodifica y valida la firma/expiración del JWT. Lanza PyJWTError."""
    settings = get_settings()
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])


# ----------------------------------------------------------------------
# RBAC
# ----------------------------------------------------------------------
def ensure_sistema_permitido(user: Usuario, sistema: str | None) -> None:
    """Valida RBAC por plataforma.

    - admin:   accede a todos los sistemas.
    - editor:  solo sus sistemas_permitidos asignados (nunca el ámbito global).
    - viewer:  sin permisos de escritura.
    """
    if user.rol is Rol.ADMIN:
        return
    if user.rol is Rol.EDITOR:
        if sistema and sistema in (user.sistemas_permitidos or []):
            return
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El sistema solicitado no esta asignado a tu usuario",
        )
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="El rol viewer no puede modificar contenido",
    )

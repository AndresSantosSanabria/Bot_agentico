"""Inyección de dependencias de la API versionada.

Único punto de la aplicación que lee `request.app.state.*` (lo llena el
composition root en `app/main.py`). Las rutas sólo usan `Depends(...)`.
"""
from __future__ import annotations

from typing import Annotated

import asyncpg
import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.security import decode_token
from app.domain.entities import Usuario
from app.domain.ports import (
    EventBus,
    IntentRepo,
    DocumentRepo,
    NodeRepo,
    SessionStore,
    UserRepo,
)
from app.application.ai_provider import AIProvider
from app.application.auth_service import AuthService
from app.application.intent_router import IntentRouter
from app.application.turn_service import TurnService

_bearer = HTTPBearer(auto_error=False)


# ----------------------------------------------------------------------
# Recursos del composition root
# ----------------------------------------------------------------------
def get_pool(request: Request) -> asyncpg.Pool:
    return request.app.state.pool


def get_user_repo(request: Request) -> UserRepo:
    return request.app.state.users


def get_node_repo(request: Request) -> NodeRepo:
    return request.app.state.nodes


def get_intent_repo(request: Request) -> IntentRepo:
    return request.app.state.intents


def get_document_repo(request: Request) -> DocumentRepo:
    return request.app.state.documents


def get_knowledge_service(request: Request):
    return request.app.state.knowledge


def get_session_store(request: Request) -> SessionStore:
    return request.app.state.sessions


def get_ai_provider(request: Request) -> AIProvider:
    return request.app.state.ai


def get_intent_router(request: Request) -> IntentRouter:
    return request.app.state.router


def get_event_bus(request: Request) -> EventBus:
    """Bus de eventos de dominio (FASE 4): lo publican los casos de uso."""
    return request.app.state.events


def get_turn_service(request: Request) -> TurnService:
    """Caso de uso `TurnService` (FASE 3): turno completo de chat."""
    return request.app.state.turn_service


def get_auth_service(
    users: Annotated[UserRepo, Depends(get_user_repo)],
    events: Annotated[EventBus, Depends(get_event_bus)],
) -> AuthService:
    """Caso de uso `AuthService` (FASE 3): login y gestión de usuarios."""
    return AuthService(users, events)


def get_environment_api_key(request: Request) -> str:
    return request.app.state.environment_api_key


# ----------------------------------------------------------------------
# Autenticación / autorización
# ----------------------------------------------------------------------
async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    users: Annotated[UserRepo, Depends(get_user_repo)],
) -> Usuario:
    """Resuelve el usuario activo a partir de `Authorization: Bearer <jwt>`."""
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

    user = await users.get_by_id(payload.get("sub", ""))
    if user is None or not user.activo:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario inexistente o desactivado",
        )
    return user


def require_roles(*roles: str):
    """Factory de dependencias: restringe el endpoint a los roles indicados."""

    async def dependency(
        user: Annotated[Usuario, Depends(get_current_user)],
    ) -> Usuario:
        if user.rol.value not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Rol '{user.rol.value}' sin permisos para esta operacion",
            )
        return user

    return dependency


CurrentUser = Annotated[Usuario, Depends(get_current_user)]

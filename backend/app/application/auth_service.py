"""Caso de uso: autenticación y administración de usuarios (RBAC).

La lógica de negocio (credenciales, duplicados, autoprotecciones del
administrador) vive aquí; las rutas HTTP sólo traducen estos errores a
estados HTTP. Era lógica embebida en `api/routes/auth.py` (FASE 3).
"""
from __future__ import annotations

import logging

from app.core.security import create_access_token, hash_password, verify_password
from app.domain.entities import Usuario
from app.domain.events import DomainEvent, UserCreated, UserDeleted, UserUpdated
from app.domain.ports import EventBus, UserRepo
from app.domain.schemas import (
    LoginRequest,
    TokenResponse,
    UserCreate,
    UserOut,
    UserUpdate,
)

logger = logging.getLogger(__name__)


class InvalidCredentialsError(Exception):
    """Credenciales incorrectas o usuario inactivo (HTTP 401)."""


class DuplicateUserError(Exception):
    """Ya existe un usuario con ese nombre (HTTP 409)."""


class UserNotFoundError(Exception):
    """Usuario inexistente o desactivado (HTTP 404)."""


class ForbiddenSelfAction(Exception):
    """Autoprotecciones: no desactivarse ni degradarse a uno mismo (HTTP 400)."""


class AuthService:
    """Autentica y gestiona usuarios del panel de control."""

    def __init__(self, users: UserRepo, events: EventBus | None = None) -> None:
        self.users = users
        self.events = events

    async def _publish(self, event: DomainEvent) -> None:
        """Publica el hecho; un consumidor caído jamás afecta a la operación."""
        if self.events is None:
            return
        try:
            await self.events.publish(event)
        except Exception:  # noqa: BLE001
            logger.warning(
                "no se pudo publicar %s", type(event).__name__, exc_info=True
            )

    @staticmethod
    def user_out(user: Usuario) -> UserOut:
        """Entidad -> DTO: `password_hash` jamás sale por la API."""
        return UserOut(
            id=str(user.id),
            username=user.username,
            nombre=user.nombre or "",
            rol=user.rol.value,
            sistemas_permitidos=list(user.sistemas_permitidos or []),
            activo=bool(user.activo),
        )

    async def login(self, payload: LoginRequest) -> TokenResponse:
        """Valida credenciales y emite el JWT con rol para el panel."""
        user = await self.users.get_by_username(payload.username)
        if (
            user is None
            or not user.activo
            or not verify_password(payload.password, user.password_hash)
        ):
            raise InvalidCredentialsError("Credenciales incorrectas")
        return TokenResponse(
            access_token=create_access_token(user),
            user=self.user_out(user),
        )

    async def create_user(self, payload: UserCreate) -> UserOut:
        if await self.users.get_by_username(payload.username):
            raise DuplicateUserError("El usuario ya existe")
        user = await self.users.create(
            username=payload.username,
            password_hash=hash_password(payload.password),
            nombre=payload.nombre,
            rol=payload.rol,
            sistemas_permitidos=payload.sistemas_permitidos,
        )
        await self._publish(
            UserCreated(user_id=str(user.id), username=user.username, rol=user.rol.value)
        )
        return self.user_out(user)

    async def update_user(
        self, user_id: str, payload: UserUpdate, admin: Usuario
    ) -> UserOut:
        existing = await self.users.get_by_id(user_id)
        if existing is None or not existing.activo:
            raise UserNotFoundError("Usuario no encontrado")

        fields = payload.model_dump(exclude_unset=True)
        # Nombres de campo del DTO (antes de mapear password -> password_hash)
        changed_fields = tuple(sorted(fields))

        # Protecciones: no auto-desactivarse ni perder el rol admin propio
        if str(existing.id) == str(admin.id):
            if fields.get("activo") is False:
                raise ForbiddenSelfAction("No puedes desactivarte a ti mismo")
            if fields.get("rol") and fields["rol"] != "admin":
                raise ForbiddenSelfAction("No puedes cambiar tu propio rol")

        if fields.get("password"):
            fields["password_hash"] = hash_password(fields.pop("password"))

        updated = await self.users.update(user_id, fields)
        if updated is None:
            raise UserNotFoundError("Usuario no encontrado")
        await self._publish(
            UserUpdated(
                user_id=str(updated.id),
                username=updated.username,
                changed_fields=changed_fields,
            )
        )
        return self.user_out(updated)

    async def delete_user(self, user_id: str, admin: Usuario) -> UserOut:
        existing = await self.users.get_by_id(user_id)
        if existing is None or not existing.activo:
            raise UserNotFoundError("Usuario no encontrado")
        if str(existing.id) == str(admin.id):
            raise ForbiddenSelfAction("No puedes eliminarte a ti mismo")

        deleted = await self.users.soft_delete(user_id)
        if deleted is None:
            raise UserNotFoundError("Usuario no encontrado")
        await self._publish(
            UserDeleted(user_id=str(deleted.id), username=deleted.username)
        )
        return self.user_out(deleted)

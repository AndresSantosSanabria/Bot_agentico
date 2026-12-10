"""Repositorio de usuarios del panel (agregado `Usuario`, RBAC)."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

import asyncpg

from app.domain.entities import Usuario
from app.infrastructure.persistence.pg import _common as sql


class PgUserRepo:
    """Implementación Postgres del puerto `UserRepo`."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def get_by_id(self, user_id: str) -> Usuario | None:
        uid = sql.to_uuid(user_id)
        if uid is None:
            return None
        rec = await self._pool.fetchrow(
            f"SELECT {sql.USER_COLUMNS} FROM usuarios_panel WHERE id = $1", uid
        )
        return sql.entity(Usuario, rec)

    async def get_by_username(self, username: str) -> Usuario | None:
        """Único punto que carga `password_hash` (necesario para bcrypt)."""
        rec = await self._pool.fetchrow(
            f"SELECT {sql.USER_AUTH_COLUMNS} FROM usuarios_panel WHERE username = $1",
            username,
        )
        return sql.entity(Usuario, rec)

    async def list(
        self, *, limit: int = sql.DEFAULT_PAGE_SIZE, offset: int = 0
    ) -> Sequence[Usuario]:
        records = await self._pool.fetch(
            f"SELECT {sql.USER_COLUMNS} FROM usuarios_panel "
            "ORDER BY activo DESC, username ASC LIMIT $1 OFFSET $2",
            limit,
            offset,
        )
        return [sql.entity(Usuario, r) for r in records]

    async def count(self) -> int:
        return int(await self._pool.fetchval("SELECT count(*) FROM usuarios_panel") or 0)

    async def create(
        self,
        *,
        username: str,
        password_hash: str,
        nombre: str,
        rol: str,
        sistemas_permitidos: list[str],
    ) -> Usuario:
        rec = await self._pool.fetchrow(
            """
            INSERT INTO usuarios_panel
                (username, password_hash, nombre, rol, sistemas_permitidos, activo)
            VALUES ($1, $2, $3, $4, $5, TRUE)
            RETURNING id, username, nombre, rol, sistemas_permitidos, activo
            """,
            username,
            password_hash,
            nombre,
            rol,
            sistemas_permitidos,
        )
        return sql.entity(Usuario, rec)

    async def update(self, user_id: str, fields: Mapping[str, Any]) -> Usuario | None:
        uid = sql.to_uuid(user_id)
        if uid is None or not fields:
            return None
        set_clause, values = sql.set_clause(fields, sql.USER_UPDATABLE_COLUMNS)
        rec = await self._pool.fetchrow(
            f"UPDATE usuarios_panel SET {set_clause} WHERE id = ${len(values) + 1} "
            f"AND activo = TRUE RETURNING {sql.USER_COLUMNS}",
            *values,
            uid,
        )
        return sql.entity(Usuario, rec)

    async def soft_delete(self, user_id: str) -> Usuario | None:
        """Baja lógica: queda inactivo y su token deja de ser válido."""
        uid = sql.to_uuid(user_id)
        if uid is None:
            return None
        rec = await self._pool.fetchrow(
            f"UPDATE usuarios_panel SET activo = FALSE, updated_at = now() "
            f"WHERE id = $1 RETURNING {sql.USER_COLUMNS}",
            uid,
        )
        return sql.entity(Usuario, rec)

    async def ensure_seed(
        self, *, username: str, password_hash: str, nombre: str
    ) -> None:
        """Crea el administrador inicial si la tabla está vacía (primer arranque)."""
        exists = await self._pool.fetchval(
            "SELECT 1 FROM usuarios_panel WHERE username = $1", username
        )
        if exists:
            return
        await self._pool.execute(
            """
            INSERT INTO usuarios_panel
                (username, password_hash, nombre, rol, sistemas_permitidos, activo)
            VALUES ($1, $2, $3, 'admin', '{}', TRUE)
            ON CONFLICT (username) DO NOTHING
            """,
            username,
            password_hash,
            nombre,
        )

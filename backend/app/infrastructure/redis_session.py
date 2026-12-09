"""Repositorio asíncrono de estado compacto de sesión en Redis (TTL configurable).

Guarda ÚNICAMENTE el estado mínimo de la sesión:
`sistema_activo`, `nodo_actual`, `turnos` y `ultima_ruta`.
Nunca almacena historiales largos: el frontend reenvía solo el turno actual.
"""
from __future__ import annotations

import json
from typing import Any

import redis.asyncio as aioredis

from app.core.config import get_settings

_KEY_PREFIX = "helpdesk:session:"


class SessionRepository:
    """Acceso a la memoria de sesión con expiración automática (30 min por defecto)."""

    def __init__(self, url: str | None = None, ttl: int | None = None) -> None:
        settings = get_settings()
        self._ttl = ttl if ttl is not None else settings.session_ttl_seconds
        self._client = aioredis.from_url(
            url or settings.redis_url,
            decode_responses=True,
        )

    @staticmethod
    def _key(session_id: str) -> str:
        return f"{_KEY_PREFIX}{session_id}"

    async def get(self, session_id: str) -> dict[str, Any] | None:
        """Devuelve el estado de la sesión o None si expiró/no existe."""
        raw = await self._client.get(self._key(session_id))
        if not raw:
            return None
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return None
        return data if isinstance(data, dict) else None

    async def save(self, session_id: str, state: dict[str, Any]) -> None:
        """Serializa el estado y lo guarda refrescando el TTL."""
        await self._client.setex(
            self._key(session_id),
            self._ttl,
            json.dumps(state, ensure_ascii=False, separators=(",", ":")),
        )

    async def delete(self, session_id: str) -> None:
        await self._client.delete(self._key(session_id))

    async def close(self) -> None:
        """Cierra el cliente Redis al apagar la aplicación."""
        try:
            await self._client.aclose()
        except Exception:  # pragma: no cover - el cierre no debe tumbar el shutdown
            pass

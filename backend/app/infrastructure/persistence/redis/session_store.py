"""Almacén de sesión en Redis con escritura optimista (WATCH / versión).

Guarda ÚNICAMENTE el estado compacto de la sesión (`SessionState`): nunca
historiales largos, porque el frontend reenvía sólo el turno actual.
"""
from __future__ import annotations

import json
import logging
from typing import Any

import redis.asyncio as aioredis
from redis.exceptions import WatchError

from app.core.config import get_settings
from app.domain.entities import SessionState
from app.domain.errors import SessionConflictError

logger = logging.getLogger(__name__)

_KEY_PREFIX = "helpdesk:session:"


class RedisSessionStore:
    """Memoria de sesión con TTL y bloqueo optimista por token de versión."""

    def __init__(
        self,
        url: str | None = None,
        ttl: int | None = None,
        *,
        max_attempts: int = 3,
    ) -> None:
        settings = get_settings()
        self._ttl = ttl if ttl is not None else settings.session_ttl_seconds
        self._max_attempts = max(1, max_attempts)
        self._client = aioredis.from_url(url or settings.redis_url, decode_responses=True)

    @staticmethod
    def _key(session_id: str) -> str:
        return f"{_KEY_PREFIX}{session_id}"

    @staticmethod
    def _decode(raw: Any) -> SessionState | None:
        if not raw:
            return None
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return None
        if not isinstance(data, dict):
            return None
        try:
            return SessionState.model_validate(data)
        except ValueError:
            return None

    @staticmethod
    def _encode(state: SessionState) -> str:
        return json.dumps(state.model_dump(), ensure_ascii=False, separators=(",", ":"))

    async def get(self, session_id: str) -> SessionState | None:
        """Devuelve el estado o None si expiró / no existe / está corrupto."""
        return self._decode(await self._client.get(self._key(session_id)))

    async def save(self, session_id: str, state: SessionState) -> SessionState:
        """Escritura optimista: `WATCH` + comparación de `version`.

        Si otra escritura ganó la carrera, lanza `SessionConflictError` para
        que el llamante relea y reintente; así dos turnos concurrentes no se
        pisan mutuamente (lost-update).
        """
        key = self._key(session_id)
        last_found: int | None = None
        for _ in range(self._max_attempts):
            pipe = self._client.pipeline(transaction=True)
            try:
                await pipe.watch(key)
                stored = self._decode(await pipe.get(key))
                last_found = stored.version if stored is not None else None
                if stored is not None and stored.version != state.version:
                    continue  # releer: la versión cambió debajo de nosotros
                state = state.model_copy(update={"version": state.version + 1})
                pipe.multi()
                pipe.setex(key, self._ttl, self._encode(state))
                await pipe.execute()
                return state
            except WatchError:
                continue  # otra transacción tocó la clave: reintento
            finally:
                await pipe.unwatch()
        raise SessionConflictError(session_id, state.version, last_found)

    async def delete(self, session_id: str) -> None:
        await self._client.delete(self._key(session_id))

    async def close(self) -> None:
        """Cierra el cliente Redis al apagar la aplicación."""
        try:
            await self._client.aclose()
        except Exception:  # pragma: no cover - el cierre no debe tumbar el shutdown
            logger.debug("no se pudo cerrar el cliente Redis", exc_info=True)

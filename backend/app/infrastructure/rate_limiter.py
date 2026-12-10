"""Rate limiting por IP con ventana deslizante en Redis (C2).

Una sola llamada atómica (script Lua) limpia la ventana, comprueba el
límite y registra el intento. Si Redis no está disponible se **permite** el
turno: la disponibilidad del chat prima sobre la cuota, y el incidente queda
trazado en logs.
"""
from __future__ import annotations

import logging
import time
import uuid

import redis.asyncio as aioredis

logger = logging.getLogger(__name__)

_KEY_PREFIX = "helpdesk:ratelimit:"

# ZREMRANGEBYSCORE + ZCARD + (ZADD/EXPIRE si hay cupo): todo en un solo round-trip.
_SLIDING_WINDOW = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window_ms = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window_ms)
if redis.call('ZCARD', key) < limit then
    redis.call('ZADD', key, now, ARGV[4])
    redis.call('EXPIRE', key, math.ceil(window_ms / 1000) + 1)
    return 1
end
return 0
"""


class SlidingWindowRateLimiter:
    """Cuota `limit` peticiones cada `window_seconds` por clave (IP)."""

    def __init__(self, url: str, *, limit: int, window_seconds: int) -> None:
        self.limit = int(limit)
        self.window_seconds = int(window_seconds)
        self._client = aioredis.from_url(url, decode_responses=True)

    @staticmethod
    def _key(identity: str) -> str:
        return f"{_KEY_PREFIX}{identity}"

    async def allow(self, identity: str) -> bool:
        """True si la petición cabe en la ventana. Falla abierto (permite)."""
        now_ms = int(time.time() * 1000)
        try:
            result = await self._client.eval(
                _SLIDING_WINDOW,
                1,
                self._key(identity),
                now_ms,
                self.window_seconds * 1000,
                self.limit,
                # Miembro único por intento: dos hits en el mismo milisegundo no colisionan.
                f"{now_ms}:{uuid.uuid4().hex}",
            )
        except Exception as exc:  # noqa: BLE001 - Redis caído no debe tumbar el chat
            logger.warning("rate-limit no disponible, se permite el turno: %s", exc)
            return True
        return int(result) == 1

    async def close(self) -> None:
        try:
            await self._client.aclose()
        except Exception:  # pragma: no cover - el cierre no debe tumbar el apagado
            pass

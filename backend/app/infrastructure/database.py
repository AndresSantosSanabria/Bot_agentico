"""Pool de conexiones asyncpg con registro del tipo `vector` de pgvector."""
from __future__ import annotations

import asyncio
import json
import logging

import asyncpg
from pgvector.asyncpg import register_vector

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_pool: asyncpg.Pool | None = None

# Reintentos ante la carrera típica "Postgres aún en recuperación" al arrancar
_CONNECT_ATTEMPTS = 10
_CONNECT_DELAY_SECONDS = 2.0


async def _init_connection(conn: asyncpg.Connection) -> None:
    """Codecs por conexión: pgvector (vector) y jsonb (dict/list en Python)."""
    await register_vector(conn)
    await conn.set_type_codec(
        "jsonb",
        # El repositorio envía JSON ya serializado (str) y espera dict/list al leer.
        encoder=lambda value: value if isinstance(value, str) else json.dumps(value, ensure_ascii=False),
        decoder=json.loads,
        schema="pg_catalog",
    )


async def init_pool() -> asyncpg.Pool:
    """Crea el pool compartido (una sola vez por proceso) con reintentos."""
    global _pool
    settings = get_settings()
    last_error: Exception | None = None

    for attempt in range(1, _CONNECT_ATTEMPTS + 1):
        try:
            _pool = await asyncpg.create_pool(
                dsn=settings.database_url,
                min_size=2,
                max_size=10,
                command_timeout=60,
                init=_init_connection,  # codecs: vector(pgvector) + jsonb
            )
            return _pool
        except (asyncpg.PostgresError, OSError) as exc:
            last_error = exc
            logger.warning(
                "PostgreSQL no disponible (intento %d/%d): %s",
                attempt,
                _CONNECT_ATTEMPTS,
                exc.__class__.__name__,
            )
            if attempt < _CONNECT_ATTEMPTS:
                await asyncio.sleep(_CONNECT_DELAY_SECONDS)

    raise RuntimeError(
        f"No se pudo conectar a PostgreSQL tras {_CONNECT_ATTEMPTS} intentos"
    ) from last_error


async def close_pool() -> None:
    """Cierra el pool al apagar la aplicación."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_pool() -> asyncpg.Pool:
    """Devuelve el pool activo. Lanza RuntimeError si la app no está inicializada."""
    if _pool is None:
        raise RuntimeError("El pool de base de datos no esta inicializado")
    return _pool

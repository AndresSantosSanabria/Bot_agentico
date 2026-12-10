"""Adaptadores de memoria (Redis)."""
from __future__ import annotations

# Reexportado aquí por compatibilidad: el error es de dominio
# (`app.domain.errors`), lo lanza este adaptador y lo consume la aplicación.
from app.domain.errors import SessionConflictError
from app.infrastructure.persistence.redis.session_store import RedisSessionStore

__all__ = ["RedisSessionStore", "SessionConflictError"]

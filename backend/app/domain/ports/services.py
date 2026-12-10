"""Puertos de servicios: sesión, cola de trabajos, herramientas y trazas."""
from __future__ import annotations

from typing import Protocol

from app.domain.entities import SessionState
from app.domain.value_objects import TraceRecord


class SessionStore(Protocol):
    """Memoria de sesión con expiración y escritura optimista.

    `save` falla con conflicto si otra escritura avanzó `version` entre la
    lectura y la escritura (evita el lost-update entre turnos concurrentes).
    """

    async def get(self, session_id: str) -> SessionState | None: ...

    async def save(self, session_id: str, state: SessionState) -> SessionState: ...

    async def delete(self, session_id: str) -> None: ...

    async def close(self) -> None: ...


class TraceSink(Protocol):
    """Destino de las trazas de turno (observabilidad)."""

    async def record(self, trace: TraceRecord) -> None: ...


class JobQueue(Protocol):
    """Cola de trabajos asíncronos (vectorización, reindexado).

    Implementación en Fase 5.
    """

    async def enqueue(self, job_type: str, payload: dict) -> str: ...

    async def start(self) -> None: ...

    async def stop(self) -> None: ...


class ToolRegistry(Protocol):
    """Registro de herramientas invocables por el agente.

    Implementación en Fase 5.
    """

    def register(self, name: str, handler) -> None: ...

    def get(self, name: str): ...

    def names(self) -> list[str]: ...

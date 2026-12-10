"""Bus de eventos de dominio (adaptadores de infraestructura).

Sólo lo compone el composition root (`app/main.py`): la capa de aplicación
recibe el bus a través del puerto `EventBus`.
"""
from __future__ import annotations

from app.infrastructure.events.in_memory_bus import InMemoryEventBus

__all__ = ["InMemoryEventBus"]

"""Contratos del dominio (hexagonal): sólo `typing.Protocol`, sin I/O."""
from __future__ import annotations

from app.domain.ports.events import EventBus, EventHandler
from app.domain.ports.gateways import (
    BackendFactory,
    EmbeddingGateway,
    LLMBackend,
    LLMGateway,
)
from app.domain.ports.repositories import DocumentRepo, IntentRepo, NodeRepo, UserRepo
from app.domain.ports.services import JobQueue, SessionStore, ToolRegistry, TraceSink

__all__ = [
    "BackendFactory",
    "DocumentRepo",
    "EmbeddingGateway",
    "EventBus",
    "EventHandler",
    "IntentRepo",
    "JobQueue",
    "LLMBackend",
    "LLMGateway",
    "NodeRepo",
    "SessionStore",
    "ToolRegistry",
    "TraceSink",
    "UserRepo",
]

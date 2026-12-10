"""Eventos de dominio: hechos inmutables publicados por los casos de uso.

El bus (`domain/ports/events.py`) los despacha a consumidores (persistencia
de trazas, log de auditoría, futuro hub de sub-agentes). Los casos de uso
publican el hecho y no esperan nada de sus suscriptores.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.domain.enums import NivelCascade


def _now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class DomainEvent:
    """Base: ocurre una vez, no se muta y lleva su marca de tiempo."""

    occurred_at: datetime = field(default_factory=_now, kw_only=True)


@dataclass(frozen=True)
class TurnCompleted(DomainEvent):
    """Un turno terminó: la cascada eligió nodo y ruta (fuente de trazas)."""

    session_id: str
    node_id: str
    sistema: str | None
    ruta: NivelCascade
    intencion: str | None
    confianza: float | None
    motivo: str
    escala_a_agente: bool


@dataclass(frozen=True)
class AgentEscalationRequested(DomainEvent):
    """Nivel 2/3: el nodo pide sub-agente (hub-and-spoke futuro)."""

    session_id: str
    node_id: str
    sistema: str | None
    motivo: str


@dataclass(frozen=True)
class UserCreated(DomainEvent):
    user_id: str
    username: str
    rol: str


@dataclass(frozen=True)
class UserUpdated(DomainEvent):
    user_id: str
    username: str
    changed_fields: tuple[str, ...]


@dataclass(frozen=True)
class UserDeleted(DomainEvent):
    user_id: str
    username: str


@dataclass(frozen=True)
class AIConfigUpdated(DomainEvent):
    """Cambio de configuración IA desde el panel.

    Nunca incluye la clave: se cifra en PostgreSQL y no sale por la API.
    """

    usar_clave_entorno: bool
    base_url: str
    embedding_model: str
    intent_model: str
    guide_model: str
    guia_diagnostico: bool

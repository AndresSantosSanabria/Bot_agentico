"""Objetos de valor: inmutables o de uso puntual, sin dependencias externas."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from app.domain.enums import NivelCascade
from app.domain.entities import Nodo


@dataclass(slots=True)
class RouteResult:
    """Resultado de la cascada: nodo destino + auditoría del turno."""

    node: Nodo
    ruta: str
    intencion: str | None
    confianza: float | None
    escala_a_agente: bool
    motivo: str
    entidades: list[dict[str, str]] | None = None
    requiere_aclaracion: bool = False
    contexto_acceso_pendiente: bool = False


@dataclass(slots=True)
class AuditRecord:
    """Auditoría devuelvida al cliente en `ChatResponse.audit`."""

    ruta: str
    sistema: str | None
    intencion: str | None
    confianza: float | None
    escala_a_agente: bool
    motivo: str
    entidades: list[dict[str, str]] = field(default_factory=list)
    requiere_aclaracion: bool = False

    def to_dict(self) -> dict:
        return {
            "ruta": self.ruta,
            "sistema": self.sistema,
            "intencion": self.intencion,
            "confianza": self.confianza,
            "escala_a_agente": self.escala_a_agente,
            "motivo": self.motivo,
            "entidades": self.entidades,
            "requiere_aclaracion": self.requiere_aclaracion,
        }


@dataclass(slots=True)
class TraceRecord:
    """Trazabilidad persistible de un turno (puerto `TraceSink`)."""

    session_id: str
    node_id: str
    sistema: str | None
    ruta: NivelCascade
    intencion: str | None
    confianza: float | None
    motivo: str
    escala_a_agente: bool
    created_at: datetime | None = None

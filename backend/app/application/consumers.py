"""Consumidores de eventos de dominio (suscriptos en el composition root).

Viven en la capa de aplicación porque sólo dependen de puertos (`TraceSink`)
y del dominio: son casos de uso reactivos a los hechos publicados.
"""
from __future__ import annotations

import logging

from app.domain.events import DomainEvent, TurnCompleted
from app.domain.ports import TraceSink
from app.domain.value_objects import TraceRecord

logger = logging.getLogger(__name__)


class TraceConsumer:
    """Persiste la traza del turno (puerto `TraceSink`) vía `TurnCompleted`.

    Sustituye a la llamada directa del turno: la persistencia de trazas es
    ahora un suscriptor más, desacoplada del caso de uso.
    """

    def __init__(self, traces: TraceSink) -> None:
        self.traces = traces

    async def __call__(self, event: TurnCompleted) -> None:
        try:
            await self.traces.record(
                TraceRecord(
                    session_id=event.session_id,
                    node_id=event.node_id,
                    sistema=event.sistema,
                    ruta=event.ruta,
                    intencion=event.intencion,
                    confianza=event.confianza,
                    motivo=event.motivo,
                    escala_a_agente=event.escala_a_agente,
                )
            )
        except Exception:  # noqa: BLE001 - la auditoría jamás rompe el turno
            logger.warning("no se pudo registrar la traza del turno", exc_info=True)


class AuditLogConsumer:
    """Registro en logs de hechos relevantes (usuarios, config IA, escalado)."""

    async def __call__(self, event: DomainEvent) -> None:
        logger.info("evento_dominio %s | %s", type(event).__name__, event)

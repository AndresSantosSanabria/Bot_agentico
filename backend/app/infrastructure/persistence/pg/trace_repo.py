"""Repositorio de trazas de turno (puerto `TraceSink`)."""
from __future__ import annotations

import asyncio
import logging

import asyncpg

from app.domain.value_objects import TraceRecord

logger = logging.getLogger(__name__)

# Una traza jamás debe retrasar la respuesta del chat.
_RECORD_TIMEOUT_SECONDS = 1.0


class PgTraceSink:
    """Persiste la auditoría de cada turno en `traces`.

    Nunca rompe el chat: un fallo o una lentitud de escritura se registra y
    se ignora (la traza es observabilidad, no parte de la respuesta).
    """

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def record(self, trace: TraceRecord) -> None:
        try:
            await asyncio.wait_for(
                self._pool.execute(
                    """
                    INSERT INTO traces
                        (session_id, node_id, sistema, ruta, intencion, confianza,
                         motivo, escala_agente)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                    """,
                    trace.session_id,
                    trace.node_id,
                    trace.sistema,
                    trace.ruta.value,
                    trace.intencion,
                    trace.confianza,
                    trace.motivo,
                    trace.escala_a_agente,
                ),
                timeout=_RECORD_TIMEOUT_SECONDS,
            )
        except Exception:  # noqa: BLE001 - la observabilidad no puede tumbar el turno
            logger.warning("no se pudo persistir la traza del turno", exc_info=True)

    async def prune(self, keep_days: int = 30) -> int:
        """Purga trazas antiguas (retención; ver `infrastructure/migrations`)."""
        status = await self._pool.execute(
            "DELETE FROM traces WHERE creado_en < now() - ($1 || ' days')::interval",
            str(keep_days),
        )
        return int(status.split()[-1]) if status.split() else 0

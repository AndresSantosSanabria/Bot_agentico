"""Tabla de trazas de turno (puerto `TraceSink`, observabilidad).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-09
"""
from __future__ import annotations

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS traces (
            id           BIGSERIAL PRIMARY KEY,
            session_id   TEXT NOT NULL DEFAULT '',
            node_id      TEXT NOT NULL DEFAULT '',
            sistema      TEXT,
            ruta         TEXT NOT NULL DEFAULT '',
            intencion    TEXT,
            confianza    DOUBLE PRECISION,
            motivo       TEXT NOT NULL DEFAULT '',
            escala_agente BOOLEAN NOT NULL DEFAULT FALSE,
            creado_en    TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_traces_session ON traces (session_id, creado_en DESC)"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_traces_creado ON traces (creado_en)"
    )


def downgrade() -> None:  # pragma: no cover - el esquema es forward-only
    raise NotImplementedError("Migracion irreversible: no hay downgrade de `traces`.")

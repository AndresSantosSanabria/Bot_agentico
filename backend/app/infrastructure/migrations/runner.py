"""Aplica las migraciones de Alembic (una sola fuente de verdad del esquema).

Sustituye al `schema.sql` que se montaba en `docker-entrypoint-initdb.d` y a
los `CREATE/ALTER TABLE` que corrían en tiempo de arranque.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

from alembic import command
from alembic.config import Config

MIGRATIONS_DIR = Path(__file__).resolve().parent
ALEMBIC_INI = MIGRATIONS_DIR / "alembic.ini"


def _config(database_url: str) -> Config:
    cfg = Config(str(ALEMBIC_INI))
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.set_main_option("sqlalchemy.url", database_url)
    return cfg


async def upgrade_to_head(database_url: str) -> None:
    """Ejecuta `alembic upgrade head` sobre la URL indicada.

    `command.upgrade` es síncrono y arranca su propio event loop, así que se
    ejecuta en un hilo: el lifespan de FastAPI ya tiene el loop corriendo.
    """
    await asyncio.to_thread(command.upgrade, _config(database_url), "head")

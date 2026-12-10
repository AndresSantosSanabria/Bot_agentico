"""Entorno de Alembic: conecta con PostgreSQL+pgvector y aplica las migraciones.

Se ejecuta tanto desde el CLI (`alembic upgrade head`) como desde el arranque
de la aplicación (`runner.upgrade_to_head`, en un hilo para no chocar con el
event loop vivo del lifespan).
"""
from __future__ import annotations

import asyncio

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings

config = context.config

# La URL la inyecta `runner`; sin ella se cae a la configuración de la app.
_configured_url = config.get_main_option("sqlalchemy.url") or ""


def _async_url(url: str) -> str:
    """Convierte `postgresql://` al dialecto asíncrono que exige SQLAlchemy."""
    if url.startswith("postgresql+asyncpg://"):
        return url
    if url.startswith("postgres://"):
        return "postgresql+asyncpg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+asyncpg://" + url[len("postgresql://"):]
    return url


DATABASE_URL = _async_url(_configured_url or get_settings().database_url)


def run_migrations_offline() -> None:
    """Modo `--sql`: genera el DDL sin tocar la base de datos."""
    context.configure(
        url=DATABASE_URL,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(connection=connection, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    engine = create_async_engine(DATABASE_URL, poolclass=pool.NullPool)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await engine.dispose()


def run_migrations_online() -> None:
    """Modo normal (CLI): abre su propio event loop."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(run_async_migrations())
        return
    raise RuntimeError(
        "Alembic no puede correr dentro de un event loop vivo; "
        "usa `runner.upgrade_to_head` desde la aplicación."
    )


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

"""Configuración de IA editable desde el panel; la clave nunca se devuelve."""
from __future__ import annotations

import base64
import hashlib

import asyncpg
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


def _cipher() -> Fernet:
    secret = get_settings().jwt_secret.encode("utf-8")
    key = base64.urlsafe_b64encode(hashlib.sha256(secret).digest())
    return Fernet(key)


async def ensure_ai_config(pool: asyncpg.Pool) -> None:
    await pool.execute(
        """
        CREATE TABLE IF NOT EXISTS configuracion_ia (
            id SMALLINT PRIMARY KEY DEFAULT 1 CHECK (id = 1),
            api_key_cifrada TEXT NOT NULL DEFAULT '',
            usar_clave_entorno BOOLEAN NOT NULL DEFAULT TRUE,
            base_url TEXT NOT NULL DEFAULT '',
            embedding_model TEXT NOT NULL DEFAULT 'text-embedding-3-small',
            intent_model TEXT NOT NULL DEFAULT 'gpt-4o-mini',
            guide_model TEXT NOT NULL DEFAULT 'gpt-4o-mini',
            guia_diagnostico BOOLEAN NOT NULL DEFAULT TRUE,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )
    await pool.execute(
        "ALTER TABLE configuracion_ia ADD COLUMN IF NOT EXISTS usar_clave_entorno BOOLEAN NOT NULL DEFAULT TRUE"
    )
    await pool.execute("ALTER TABLE configuracion_ia ADD COLUMN IF NOT EXISTS base_url TEXT NOT NULL DEFAULT ''")
    await pool.execute("ALTER TABLE configuracion_ia ADD COLUMN IF NOT EXISTS embedding_model TEXT NOT NULL DEFAULT 'text-embedding-3-small'")
    await pool.execute("ALTER TABLE configuracion_ia ADD COLUMN IF NOT EXISTS intent_model TEXT NOT NULL DEFAULT 'gpt-4o-mini'")
    await pool.execute("ALTER TABLE configuracion_ia ADD COLUMN IF NOT EXISTS guide_model TEXT NOT NULL DEFAULT 'gpt-4o-mini'")
    await pool.execute(
        "INSERT INTO configuracion_ia (id) VALUES (1) ON CONFLICT (id) DO NOTHING"
    )


async def get_ai_config(pool: asyncpg.Pool) -> dict:
    row = await pool.fetchrow(
        "SELECT api_key_cifrada, usar_clave_entorno, base_url, embedding_model, intent_model, guide_model, guia_diagnostico FROM configuracion_ia WHERE id = 1"
    )
    encrypted = row["api_key_cifrada"] if row else ""
    key = ""
    if encrypted:
        try:
            key = _cipher().decrypt(encrypted.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError):
            key = ""
    return {
        "api_key": key,
        "tiene_token": bool(key),
        "usar_clave_entorno": bool(row["usar_clave_entorno"]) if row else True,
        "base_url": row["base_url"] if row else "",
        "embedding_model": row["embedding_model"] if row else "text-embedding-3-small",
        "intent_model": row["intent_model"] if row else "gpt-4o-mini",
        "guide_model": row["guide_model"] if row else "gpt-4o-mini",
        "guia_diagnostico": bool(row["guia_diagnostico"]) if row else True,
    }


async def save_ai_config(
    pool: asyncpg.Pool,
    *,
    api_key: str | None,
    clear_token: bool,
    guia_diagnostico: bool,
    base_url: str,
    embedding_model: str,
    intent_model: str,
    guide_model: str,
) -> dict:
    current = await pool.fetchrow(
        "SELECT api_key_cifrada, usar_clave_entorno FROM configuracion_ia WHERE id = 1"
    )
    current = current or {"api_key_cifrada": "", "usar_clave_entorno": True}
    use_environment_key = bool(current["usar_clave_entorno"])
    encrypted = current["api_key_cifrada"]
    if clear_token:
        encrypted = ""
        use_environment_key = False
    elif api_key:
        encrypted = _cipher().encrypt(api_key.strip().encode("utf-8")).decode("ascii")
        use_environment_key = False
    await pool.execute(
        """
        UPDATE configuracion_ia SET api_key_cifrada = $1,
            usar_clave_entorno = $2, guia_diagnostico = $3,
            base_url = $4, embedding_model = $5, intent_model = $6,
            guide_model = $7, updated_at = now() WHERE id = 1
        """,
        encrypted,
        use_environment_key,
        guia_diagnostico,
        base_url,
        embedding_model,
        intent_model,
        guide_model,
    )
    return await get_ai_config(pool)

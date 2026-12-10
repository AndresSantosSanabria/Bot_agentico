"""Utilidades compartidas por los repositorios Postgres.

Ningún nombre de columna se interpola sin pasar antes por un allowlist
(`set_clause` lanza `ValueError` si algo se escapa).
"""
from __future__ import annotations

import json
import uuid
from typing import Any, Mapping, TypeVar

import asyncpg
from pydantic import BaseModel

E = TypeVar("E", bound=BaseModel)

# Límite por defecto de los listados administrativos (cabecera X-Total-Count).
DEFAULT_PAGE_SIZE = 500
MAX_PAGE_SIZE = 500

NODE_COLUMNS = (
    "id, sistema, titulo, respuesta_texto, manual_url, palabras_clave, "
    "requiere_agente, es_clarificacion, botones, created_at, updated_at"
)

# `password_hash` sólo se selecciona en el flujo de autenticación.
USER_COLUMNS = "id, username, nombre, rol, sistemas_permitidos, activo"
USER_AUTH_COLUMNS = USER_COLUMNS + ", password_hash"

# Allowlist de columnas escribibles (C6).
USER_UPDATABLE_COLUMNS = frozenset(
    {"username", "password_hash", "nombre", "rol", "sistemas_permitidos", "activo"}
)
NODE_UPDATABLE_COLUMNS = frozenset(
    {
        "sistema",
        "titulo",
        "respuesta_texto",
        "manual_url",
        "palabras_clave",
        "requiere_agente",
        "es_clarificacion",
        "botones",
    }
)
INTENTION_UPDATABLE_COLUMNS = frozenset(
    {"texto", "sistema", "tipo_intencion", "nodo_destino_id", "embedding"}
)


def rows(records: list[asyncpg.Record]) -> list[dict]:
    return [dict(r) for r in records]


def row(record: asyncpg.Record | None) -> dict | None:
    return dict(record) if record else None


def entity(model: type[E], record: asyncpg.Record | Mapping[str, Any] | None) -> E | None:
    """Convierte una fila en entidad; los UUID salen como `str`."""
    if record is None:
        return None
    data = dict(record)
    if data.get("id") is not None:
        data["id"] = str(data["id"])
    return model.model_validate(data)


def set_clause(fields: Mapping[str, Any], allowed: frozenset[str]) -> tuple[str, list]:
    """Construye `SET col=$1, ..., updated_at=now()` validando el allowlist."""
    cols: list[str] = []
    values: list = []
    for i, (key, value) in enumerate(fields.items(), start=1):
        if key not in allowed:
            raise ValueError(f"Columna no permitida en UPDATE: {key!r}")
        cols.append(f"{key}=${i}")
        values.append(value)
    cols.append("updated_at=now()")
    return ", ".join(cols), values


def to_uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)

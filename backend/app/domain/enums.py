"""Enumerados de dominio: valores estables del modelo de negocio.

No sustituyen los `Literal` de `domain/schemas.py` (ese contrato wire se
mantiene intacto); aportan tipos con nombre para entidades y objetos de valor.
"""
from __future__ import annotations

from enum import Enum


class Rol(str, Enum):
    """Roles del panel de control (RBAC de dos niveles: rol + sistemas)."""

    ADMIN = "admin"
    EDITOR = "editor"
    VIEWER = "viewer"


class TipoIntencion(str, Enum):
    """Etiquetas del catálogo de frases ancla (mismos valores del CHECK en BD)."""

    DUDA_OPERATIVA = "duda_operativa"
    ERROR_BLOQUEO = "error_bloqueo"
    SOLICITUD_ACCION = "solicitud_accion"
    AMBIGUO = "ambiguo"


class NivelCascade(str, Enum):
    """Niveles del orquestador en cascada (auditoría de cada turno)."""

    NIVEL_0_ARBOL = "nivel_0"
    NIVEL_1A_VECTOR = "vector"
    NIVEL_1B_MICRO = "llm_json"
    NIVEL_1C_CLARIFICACION = "clarificacion"
    AGENTE_RAG = "agent_rag"

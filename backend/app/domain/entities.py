"""Entidades de dominio tipadas.

Sustituyen a los `dict` crudos que circulaban por capas. En particular
`Usuario.password_hash` deja de viajar anónimo en un diccionario: es un campo
explícito, sólo lo puebla `UserRepo.get_by_username` y jamás se serializa
(`UserOut` se construye a mano en la capa API).
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.domain.enums import Rol, TipoIntencion


class Entity(BaseModel):
    """Base de las entidades.

    `extra="ignore"`: las filas traen columnas que el dominio no modela
    (`created_at`, etc.). Los DTO wire siguen siendo `extra="forbid"`
    (ver `domain/schemas.StrictModel`).
    """

    model_config = ConfigDict(extra="ignore")


class Usuario(Entity):
    """Agregado del usuario del panel."""

    id: str
    username: str
    nombre: str = ""
    rol: Rol = Rol.VIEWER
    sistemas_permitidos: list[str] = []
    activo: bool = True
    # Sólo lo puebla `get_by_username` (login). Nunca sale por la API.
    password_hash: str = ""

    @property
    def es_admin(self) -> bool:
        return self.rol is Rol.ADMIN

    @property
    def puede_escribir(self) -> bool:
        return self.rol in (Rol.ADMIN, Rol.EDITOR)


class Nodo(Entity):
    """Nodo del árbol determinista (respuesta quemada)."""

    id: str
    sistema: str = "global"
    titulo: str = ""
    respuesta_texto: str = ""
    manual_url: str | None = None
    palabras_clave: list[str] = []
    requiere_agente: bool = False
    es_clarificacion: bool = False
    botones: list[dict[str, Any]] = []
    created_at: datetime | None = None
    updated_at: datetime | None = None


class Intencion(Entity):
    """Frase ancla del catálogo (ruta hacia un nodo)."""

    id: str
    texto: str
    sistema: str | None = None
    tipo_intencion: TipoIntencion = TipoIntencion.DUDA_OPERATIVA
    nodo_destino_id: str = ""
    tiene_embedding: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


class SessionState(Entity):
    """Estado compacto de sesión persistido en Redis (TTL configurable).

    Sólo guarda el mínimo: nunca historiales largos (el frontend reenvía el
    turno actual). `version` es el token de la escritura optimista (Fase 2).
    """

    sistema_activo: str | None = None
    nodo_actual: str | None = None
    turnos: int = 0
    ultima_ruta: str | None = None
    ultima_intencion: str | None = None
    contexto_intencion: dict[str, Any] | None = None
    guia_manual: dict[str, Any] | None = None
    guia_historial: list[dict[str, Any]] = []
    version: int = 0

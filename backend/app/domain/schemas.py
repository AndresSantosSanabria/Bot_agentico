"""Esquemas Pydantic estrictos (extra="forbid") del dominio de la mesa de ayuda."""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

Rol = Literal["admin", "editor", "viewer"]
TipoIntencion = Literal["duda_operativa", "error_bloqueo", "solicitud_accion", "ambiguo"]


class StrictModel(BaseModel):
    """Base: sin campos extra y con normalización de espacios."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# ======================================================================
# Autenticación y usuarios
# ======================================================================
class LoginRequest(StrictModel):
    username: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=6, max_length=128)


class UserOut(StrictModel):
    id: str
    username: str
    nombre: str
    rol: Rol
    sistemas_permitidos: list[str] = []
    activo: bool = True


class TokenResponse(StrictModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class UserCreate(StrictModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")
    password: str = Field(min_length=6, max_length=128)
    nombre: str = Field(default="", max_length=120)
    rol: Rol = "viewer"
    sistemas_permitidos: list[str] = []


class UserUpdate(StrictModel):
    nombre: Optional[str] = Field(default=None, max_length=120)
    rol: Optional[Rol] = None
    sistemas_permitidos: Optional[list[str]] = None
    password: Optional[str] = Field(default=None, min_length=6, max_length=128)
    activo: Optional[bool] = None


# ======================================================================
# Nodos del árbol determinista (respuestas quemadas)
# ======================================================================
class Boton(StrictModel):
    label: str = Field(min_length=1, max_length=80)
    next_node_id: str = Field(min_length=1, max_length=64)


class NodoBase(StrictModel):
    sistema: str = Field(min_length=2, max_length=40)
    titulo: str = Field(min_length=1, max_length=120)
    respuesta_texto: str = Field(min_length=1, max_length=4000)
    manual_url: Optional[str] = Field(default=None, max_length=500)
    palabras_clave: list[str] = Field(default=[], max_length=30)
    requiere_agente: bool = False
    es_clarificacion: bool = False
    botones: list[Boton] = Field(default=[], max_length=12)


class NodoCreate(NodoBase):
    id: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9_\-]+$")


class NodoUpdate(StrictModel):
    sistema: Optional[str] = Field(default=None, min_length=2, max_length=40)
    titulo: Optional[str] = Field(default=None, min_length=1, max_length=120)
    respuesta_texto: Optional[str] = Field(default=None, min_length=1, max_length=4000)
    manual_url: Optional[str] = Field(default=None, max_length=500)
    palabras_clave: Optional[list[str]] = Field(default=None, max_length=30)
    requiere_agente: Optional[bool] = None
    es_clarificacion: Optional[bool] = None
    botones: Optional[list[Boton]] = Field(default=None, max_length=12)


class NodoOut(NodoBase):
    id: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


# ======================================================================
# Intenciones / frases ancla
# ======================================================================
class IntencionBase(StrictModel):
    texto: str = Field(min_length=3, max_length=300)
    sistema: Optional[str] = Field(default=None, max_length=40)
    tipo_intencion: TipoIntencion
    nodo_destino_id: str = Field(min_length=1, max_length=64)


class IntencionCreate(IntencionBase):
    pass


class IntencionUpdate(StrictModel):
    texto: Optional[str] = Field(default=None, min_length=3, max_length=300)
    sistema: Optional[str] = Field(default=None, max_length=40)
    tipo_intencion: Optional[TipoIntencion] = None
    nodo_destino_id: Optional[str] = Field(default=None, min_length=1, max_length=64)


class IntencionOut(IntencionBase):
    id: str
    tiene_embedding: bool = False
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class SyncResult(StrictModel):
    sincronizadas: int
    pendientes: int
    detalle: str = ""


class DocumentOut(StrictModel):
    filename: str
    chunks: int
    vectorizados: int


class DocumentSyncOut(SyncResult):
    documentos: int = 0


# ======================================================================
# Chat / orquestador
# ======================================================================
class ChatRequest(StrictModel):
    message: str = Field(default="", max_length=1000)
    # Token firmado por el servidor (`<uuid>.<hmac>`): 80 caracteres útiles.
    session_id: Optional[str] = Field(default=None, max_length=160)
    sistema: Optional[str] = Field(default=None, max_length=40)
    action_id: Optional[str] = Field(default=None, max_length=64)


class BotonChat(StrictModel):
    label: str
    action_id: str


class ReplyOut(StrictModel):
    node_id: str
    sistema: str
    titulo: str
    texto: str
    manual_url: Optional[str] = None
    botones: list[BotonChat] = []
    requiere_agente: bool = False
    entidades: list[dict[str, str]] = []
    requiere_aclaracion: bool = False


class AuditOut(StrictModel):
    ruta: Literal["nivel_0", "vector", "llm_json", "clarificacion", "agent_rag"]
    sistema: Optional[str] = None
    intencion: Optional[str] = None
    confianza: Optional[float] = None
    escala_a_agente: bool = False
    motivo: str = ""
    entidades: list[dict[str, str]] = []
    requiere_aclaracion: bool = False


class ChatResponse(StrictModel):
    reply: ReplyOut
    audit: AuditOut
    session_id: str


class SistemasOut(StrictModel):
    sistemas: list[str] = []


class AIConfigUpdate(StrictModel):
    api_key: Optional[str] = Field(default=None, max_length=500)
    clear_token: bool = False
    guia_diagnostico: bool = True
    base_url: str = Field(default="", max_length=500)
    embedding_model: str = Field(default="text-embedding-3-small", min_length=1, max_length=120)
    intent_model: str = Field(default="gpt-4o-mini", min_length=1, max_length=120)
    guide_model: str = Field(default="gpt-4o-mini", min_length=1, max_length=120)


class AIConfigOut(StrictModel):
    tiene_token: bool = False
    guia_diagnostico: bool = True
    base_url: str = ""
    embedding_model: str = "text-embedding-3-small"
    intent_model: str = "gpt-4o-mini"
    guide_model: str = "gpt-4o-mini"


class HealthOut(StrictModel):
    status: str = "ok"
    ai_enabled: bool = False


# ======================================================================
# Contrato único de errores (ver app.api.errors)
# ======================================================================
class ErrorOut(StrictModel):
    """Shape garantizado en Toda respuesta de error de la API.

    `detail` mantiene la forma histórica (string o lista de errores de
    Pydantic) para no romper a los clientes existentes.
    """

    detail: str | list[dict] | dict
    code: str = Field(min_length=1, max_length=64)
    request_id: Optional[str] = Field(default=None, max_length=64)

"""Puertos de repositorio (contratos del dominio sobre persistencia).

Implementados por `infrastructure/persistence/pg/*`. El dominio sólo conoce
estos `Protocol`; nunca importa de `infrastructure/`, `application` ni `api/`.
"""
from __future__ import annotations

from typing import Any, Mapping, Protocol, Sequence

import numpy as np

from app.domain.entities import Intencion, Nodo, Usuario


class UserRepo(Protocol):
    """Usuarios del panel (RBAC)."""

    async def get_by_id(self, user_id: str) -> Usuario | None: ...

    async def get_by_username(self, username: str) -> Usuario | None: ...

    async def list(
        self, *, limit: int = 500, offset: int = 0
    ) -> Sequence[Usuario]: ...

    async def count(self) -> int: ...

    async def create(
        self,
        *,
        username: str,
        password_hash: str,
        nombre: str,
        rol: str,
        sistemas_permitidos: list[str],
    ) -> Usuario: ...

    async def update(self, user_id: str, fields: Mapping[str, Any]) -> Usuario | None: ...

    async def soft_delete(self, user_id: str) -> Usuario | None: ...

    async def ensure_seed(
        self, *, username: str, password_hash: str, nombre: str
    ) -> None: ...


class NodeRepo(Protocol):
    """Nodos del árbol determinista (Nivel 0) y su botonera."""

    async def get(self, node_id: str) -> Nodo | None: ...

    async def list(
        self,
        sistema: str | None = None,
        sistemas: Sequence[str] | None = None,
        *,
        limit: int = 500,
        offset: int = 0,
    ) -> Sequence[Nodo]: ...

    async def count(
        self, sistema: str | None = None, sistemas: Sequence[str] | None = None
    ) -> int: ...

    async def create(self, data: Mapping[str, Any]) -> Nodo: ...

    async def update(
        self, node_id: str, fields: Mapping[str, Any]
    ) -> Nodo | None: ...

    async def delete(self, node_id: str) -> bool: ...

    async def existing_ids(self, node_ids: Sequence[str]) -> set[str]: ...

    async def referencing(self, node_id: str) -> list[str]: ...

    async def systems(self) -> list[str]: ...

    async def welcome(self, sistema: str | None = None) -> Nodo | None: ...

    async def find_by_keyword(
        self, normalized_message: str, sistema: str | None = None
    ) -> Nodo | None: ...


class IntentRepo(Protocol):
    """Frases ancla del catálogo (Nivel 1) y sus proyecciones de enrutado.

    Los métodos `find_*` / `search_*` devuelven proyecciones SQL con columnas
    calculadas (`similitud`, `destino_titulo`) que no son entidades: son
    lecturas de decisión para la cascada.
    """

    async def get(self, intencion_id: str) -> Intencion | None: ...

    async def list(
        self,
        sistema: str | None = None,
        sistemas: Sequence[str] | None = None,
        *,
        limit: int = 500,
        offset: int = 0,
    ) -> Sequence[Intencion]: ...

    async def count(
        self, sistema: str | None = None, sistemas: Sequence[str] | None = None
    ) -> int: ...

    async def create(self, data: Mapping[str, Any]) -> Intencion: ...

    async def update(
        self, intencion_id: str, fields: Mapping[str, Any]
    ) -> Intencion | None: ...

    async def delete(self, intencion_id: str) -> bool: ...

    async def ensure_phrase(
        self, text: str, system: str, intent_type: str, node_id: str
    ) -> int: ...

    async def reassign_phrases(
        self, texts: Sequence[str], system: str, intent_type: str, node_id: str
    ) -> int:
        """Repara frases sembradas con el sistema equivocado (semillas previas)."""
        ...

    # --- Proyecciones de enrutado (no entidades) ---
    async def find_exact(self, normalized_text: str) -> Mapping[str, Any] | None: ...

    async def find_lexical(self, normalized_text: str) -> Mapping[str, Any] | None: ...

    async def find_by_phrase(
        self, system: str, phrase: str
    ) -> Mapping[str, Any] | None: ...

    async def search_similar(
        self, embedding: np.ndarray, limit: int = 8
    ) -> Sequence[Mapping[str, Any]]: ...

    async def top_routes(
        self, embedding: np.ndarray, limit: int = 2
    ) -> Sequence[Mapping[str, Any]]: ...

    async def catalog(self, limit: int = 250) -> Sequence[Mapping[str, Any]]: ...

    # --- Vectorización ---
    async def pending_embeddings(self, limit: int = 500) -> Sequence[Mapping[str, Any]]: ...

    async def count_pending_embeddings(self) -> int: ...

    async def save_embedding(self, intencion_id: str, vector: list[float]) -> None: ...


class DocumentRepo(Protocol):
    """Índice de fragmentos documentales para recuperación RAG."""

    async def replace_document(self, filename: str, chunks: Sequence[str]) -> None: ...
    async def pending_chunks(self, limit: int = 500) -> Sequence[Mapping[str, Any]]: ...
    async def save_embedding(self, chunk_id: str, vector: list[float]) -> None: ...
    async def search_similar(self, embedding: np.ndarray, limit: int = 6) -> Sequence[Mapping[str, Any]]: ...
    async def list_documents(self) -> Sequence[Mapping[str, Any]]: ...

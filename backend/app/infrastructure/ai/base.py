"""Contrato común de los backends LLM (multi-proveedor).

Los errores de red/API se propagan a la fachada `AIProvider` (capa de
aplicación), que los absorbe y degrada al árbol determinista (Nivel 0)
sin tumbar el turno de chat.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Mapping, Sequence


class BaseLLMBackend(ABC):
    """Capacidades declaradas + operaciones chat/embed tipadas."""

    name: str = "base"
    supports_embeddings: bool = False
    supports_json_schema: bool = False

    @abstractmethod
    async def chat(
        self,
        *,
        messages: Sequence[Mapping[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
        json_schema: Mapping[str, Any] | None = None,
    ) -> str | None:
        """Devuelve el texto de la respuesta (None si viene vacío)."""

    @abstractmethod
    async def embed(
        self, texts: Sequence[str], *, model: str
    ) -> list[list[float]] | None:
        """Vectoriza; devuelve None si el proveedor no soporta embeddings."""

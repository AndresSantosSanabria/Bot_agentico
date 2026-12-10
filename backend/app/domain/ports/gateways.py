"""Puertos de pasarela (adaptadores externos: LLM y embeddings)."""
from __future__ import annotations

from typing import Any, Mapping, Protocol, Sequence

from app.domain.entities import Nodo


class LLMGateway(Protocol):
    """Proveedor de lenguaje: micro-clasificador y guía de diagnóstico."""

    @property
    def enabled(self) -> bool: ...

    async def classify_intent(
        self, message: str, catalog: Sequence[Mapping[str, Any]]
    ) -> Mapping[str, Any] | None: ...

    async def guide_troubleshooting(
        self,
        user_message: str,
        node: Nodo,
        history: Sequence[Mapping[str, Any]] | None = None,
    ) -> str | None: ...


class EmbeddingGateway(Protocol):
    """Proveedor de vectores para la similitud coseno del Nivel 1a."""

    async def embed(self, texts: Sequence[str]) -> list[list[float]] | None: ...

    async def embed_one(self, text: str) -> list[float] | None: ...


class LLMBackend(Protocol):
    """Adaptador de bajo nivel de un proveedor LLM (multi-proveedor).

    Lo implementa `app.infrastructure.ai` (OpenAI-compatible y Anthropic);
    la fachada `AIProvider` de la capa de aplicación compone este puerto
    sin conocer al proveedor concreto.
    """

    name: str
    supports_embeddings: bool
    supports_json_schema: bool

    async def chat(
        self,
        *,
        messages: Sequence[Mapping[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
        json_schema: Mapping[str, Any] | None = None,
    ) -> str | None: ...

    async def embed(
        self, texts: Sequence[str], *, model: str
    ) -> list[list[float]] | None: ...


class BackendFactory(Protocol):
    """Construye el backend activo desde la configuración del proveedor.

    Devuelve `None` cuando falta configuración (IA deshabilitada -> Nivel 0
    honesto). `provider` es `openai` | `anthropic` | `ollama`.
    """

    def __call__(
        self, provider: str, api_key: str | None, base_url: str | None
    ) -> LLMBackend | None: ...

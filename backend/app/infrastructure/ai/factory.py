"""Fábrica de backends según el proveedor activo (`AI_PROVIDER`).

| proveedor  | backend                      | embeddings | json_schema |
|------------|------------------------------|-----------|-------------|
| `openai`   | OpenAI-compatible (defecto)  | sí        | sí          |
| `anthropic`| Messages API nativo          | no        | no          |
| `ollama`   | OpenAI-compatible (`/v1`)    | sí*       | no          |

* Ollama vectoriza si el modelo de embeddings está disponible; la columna
  `intenciones.embedding` es `vector(1536)`, así que el modelo debe tener
  esa dimensión (ver README).

Devuelve `None` si falta la clave del proveedor: la fachada queda
deshabilitada y la cascada opera en Nivel 0 (degradación honesta).
"""
from __future__ import annotations

import logging

from app.core.config import get_settings
from app.domain.ports import LLMBackend
from app.infrastructure.ai.anthropic import AnthropicBackend
from app.infrastructure.ai.openai_compatible import OpenAICompatibleBackend

logger = logging.getLogger(__name__)


def build_backend(
    provider: str, api_key: str | None, base_url: str | None
) -> LLMBackend | None:
    """Construye el backend activo. Única pieza que decide el proveedor."""
    settings = get_settings()
    active = (provider or settings.ai_provider or "openai").strip().lower()
    key = (api_key or "").strip()
    target_base = (base_url or "").strip() or None

    if active == "anthropic":
        if not key:
            logger.info("ANTHROPIC_API_KEY no configurada: IA en Nivel 0")
            return None
        return AnthropicBackend(key, target_base)

    if active == "ollama":
        return OpenAICompatibleBackend(
            key or "ollama",
            target_base or settings.ollama_base_url,
            name="ollama",
            supports_json_schema=False,
        )

    if active != "openai":
        logger.warning(
            "AI_PROVIDER desconocido '%s': se usa openai compatible", active
        )
    if not key:
        logger.info("OPENAI_API_KEY no configurada: IA en Nivel 0")
        return None
    return OpenAICompatibleBackend(key, target_base)

"""Backend OpenAI-compatible: OpenAI, Azure OpenAI, DeepSeek, LM Studio,
Ollama (endpoint `/v1`)… cualquier gateway que hable el protocolo OpenAI.

- `response_format` con JSON Schema estricto cuando el proveedor lo soporta
  (OpenAI); si falla, reintenta sin `response_format` (el prompt ya exige
  JSON puro) para no perder la clasificación.
- Embeddings vía `/embeddings` (Nivel 1a de la cascada).
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from openai import AsyncOpenAI

from app.infrastructure.ai.base import BaseLLMBackend


class OpenAICompatibleBackend(BaseLLMBackend):
    def __init__(
        self,
        api_key: str,
        base_url: str | None = None,
        *,
        name: str = "openai",
        supports_json_schema: bool = True,
    ) -> None:
        self.name = name
        self.supports_json_schema = supports_json_schema
        self.supports_embeddings = True
        self.client = AsyncOpenAI(
            api_key=api_key,
            base_url=(base_url or "").strip() or None,
            timeout=30.0,
            max_retries=2,
        )

    async def chat(
        self,
        *,
        messages: Sequence[Mapping[str, Any]],
        model: str,
        temperature: float,
        max_tokens: int,
        json_schema: Mapping[str, Any] | None = None,
    ) -> str | None:
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": [dict(message) for message in messages],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if json_schema:
            if self.supports_json_schema:
                kwargs["response_format"] = {
                    "type": "json_schema",
                    "json_schema": dict(json_schema),
                }
            else:
                kwargs["response_format"] = {"type": "json_object"}
        try:
            response = await self.client.chat.completions.create(**kwargs)
        except Exception:  # noqa: BLE001 - proveedor sin response_format
            if "response_format" not in kwargs:
                raise
            kwargs.pop("response_format")
            response = await self.client.chat.completions.create(**kwargs)
        content = (response.choices[0].message.content or "").strip()
        return content or None

    async def embed(
        self, texts: Sequence[str], *, model: str
    ) -> list[list[float]] | None:
        response = await self.client.embeddings.create(
            model=model,
            input=list(texts),
        )
        return [item.embedding for item in response.data]

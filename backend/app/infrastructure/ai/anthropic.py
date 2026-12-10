"""Backend nativo de Anthropic (Messages API).

- Sin `response_format`: el JSON de la clasificación lo garantiza el prompt
  y lo valida la fachada (catálogo de frases + rangos de confianza).
- Sin embeddings: la fachada devuelve `None` y la cascada degrada al
  respaldo léxico/clarificación (degradación honesta, Nivel 0/1c).
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

import httpx

from app.infrastructure.ai.base import BaseLLMBackend

DEFAULT_BASE_URL = "https://api.anthropic.com"
API_VERSION = "2023-06-01"


class AnthropicBackend(BaseLLMBackend):
    name = "anthropic"
    supports_embeddings = False
    supports_json_schema = False

    def __init__(self, api_key: str, base_url: str | None = None) -> None:
        self._http = httpx.AsyncClient(
            base_url=(base_url or DEFAULT_BASE_URL).rstrip("/"),
            timeout=30.0,
            headers={
                "x-api-key": api_key,
                "anthropic-version": API_VERSION,
                "content-type": "application/json",
            },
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
        # json_schema no aplica: Anthropic no expone response_format.
        system = "\n\n".join(
            str(message.get("content", ""))
            for message in messages
            if message.get("role") == "system"
        )
        conversation = [
            {"role": str(message.get("role", "user")), "content": str(message.get("content", ""))}
            for message in messages
            if message.get("role") in {"user", "assistant"}
        ]
        if not conversation:
            return None
        payload: dict[str, Any] = {
            "model": model,
            "messages": conversation,
            "max_tokens": max(1, int(max_tokens)),
            "temperature": max(0.0, min(1.0, float(temperature))),
        }
        if system:
            payload["system"] = system
        response = await self._http.post("/v1/messages", json=payload)
        response.raise_for_status()
        blocks = response.json().get("content") or []
        text = "".join(
            str(block.get("text", ""))
            for block in blocks
            if block.get("type") == "text"
        ).strip()
        return text or None

    async def embed(
        self, texts: Sequence[str], *, model: str
    ) -> list[list[float]] | None:
        return None  # Anthropic no ofrece embeddings

    async def aclose(self) -> None:
        await self._http.aclose()

"""Cliente asÃ­ncrono 100% Cloud API (OpenAI compatible).

- Embeddings: `text-embedding-3-small` (dim configurable, por defecto 1536).
- Micro-clasificador: Structured Outputs (JSON Schema estricto) con
  `gpt-4o-mini` y `max_tokens` mÃ­nimo (por defecto 100) para extraer
  {sistema, intencion, confianza} en la zona gris del router.

Sin `OPENAI_API_KEY` el proveedor queda deshabilitado y el sistema sigue
operativo en Nivel 0 (Ã¡rbol determinista) + clarificaciÃ³n.
"""
from __future__ import annotations

import json
import logging
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree
from typing import Any

from openai import AsyncOpenAI

from app.core.config import get_settings

logger = logging.getLogger(__name__)
_MANUAL_CACHE: dict[str, list[str]] = {}


def _format_history(history: list[dict[str, str]]) -> str:
    return "\n".join(
        f"{item.get('role', 'usuario')}: {str(item.get('content', ''))[:500]}"
        for item in history[-6:]
    ) or "(sin mensajes anteriores)"


def _manual_context(manual_url: str | None, query: str = "") -> str:
    """Extrae texto de una presentación PPTX local y devuelve párrafos pertinentes."""
    if not manual_url or not manual_url.startswith("/manuales/"):
        return ""
    filename = Path(manual_url.split("?", 1)[0]).name
    root = Path(__file__).resolve().parents[3]
    path = root / "frontend" / "public" / "manuales" / filename
    if not path.is_file():
        return ""
    if filename not in _MANUAL_CACHE:
        paragraphs: list[str] = []
        try:
            with zipfile.ZipFile(path) as archive:
                slides = sorted(
                    (name for name in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)),
                    key=lambda name: int(re.search(r"slide(\d+)", name).group(1)),
                )
                for slide in slides:
                    xml = ElementTree.fromstring(archive.read(slide))
                    for shape in xml.iter():
                        if shape.tag.endswith("}sp"):
                            pieces = [
                                (item.text or "").strip()
                                for item in shape.iter()
                                if item.tag.endswith("}t") and (item.text or "").strip()
                            ]
                            paragraph = " ".join(pieces)
                            if len(paragraph) > 25:
                                paragraphs.append(paragraph)
        except (OSError, KeyError, zipfile.BadZipFile, ElementTree.ParseError) as exc:
            logger.warning("No se pudo leer el manual %s: %s", filename, exc)
        _MANUAL_CACHE[filename] = paragraphs
    paragraphs = _MANUAL_CACHE[filename]
    terms = set(re.findall(r"[a-záéíóúñ0-9]{4,}", query.lower()))
    ranked = sorted(
        enumerate(paragraphs),
        key=lambda pair: sum(term in pair[1].lower() for term in terms),
        reverse=True,
    )
    return "\n".join(text for _, text in ranked[:10])[:6500]

TIPOS_INTENCION = (
    "duda_operativa",
    "error_bloqueo",
    "solicitud_accion",
    "ambiguo",
)

_SYSTEM_PROMPT = (
    "Eres un clasificador de intenciones de una mesa de ayuda institucional. "
    "Recibes una consulta de usuario y debes clasificarla en el sistema "
    "(plataforma) correcto y el tipo de intencion. Todo problema general de "
    "inicio de sesion, autenticacion, acceso o credenciales corresponde a "
    "keycloak, salvo que el usuario mencione claramente otra aplicacion. "
    "Devuelve unicamente el JSON solicitado, sin texto adicional."
)


class AIProvider:
    """Fachada async sobre la API de nube; nunca lanza errores al orquestador."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.client: AsyncOpenAI | None = None
        self.configure(self.settings.openai_api_key)

    def configure(
        self,
        api_key: str | None,
        *,
        base_url: str | None = None,
        embedding_model: str | None = None,
        intent_model: str | None = None,
        guide_model: str | None = None,
    ) -> None:
        """Aplica una clave modificada desde el panel sin reiniciar el servicio."""
        self.embedding_model = embedding_model or self.settings.embedding_model
        self.intent_model = intent_model or self.settings.llm_model
        self.guide_model = guide_model or self.settings.llm_model
        key = (api_key or "").strip()
        if key:
            self.client = AsyncOpenAI(
                api_key=key,
                base_url=(base_url or "").strip() or None,
                timeout=30.0,
                max_retries=2,
            )
        else:
            self.client = None

    @property
    def enabled(self) -> bool:
        return self.client is not None

    # ------------------------------------------------------------------
    # Embeddings (Nivel 1)
    # ------------------------------------------------------------------
    async def embed(self, texts: list[str]) -> list[list[float]] | None:
        """Vectoriza textos. Devuelve None si el proveedor estÃ¡ caÃ­do/deshabilitado."""
        if not self.client or not texts:
            return None
        try:
            response = await self.client.embeddings.create(
                model=self.embedding_model,
                input=texts,
            )
            return [item.embedding for item in response.data]
        except Exception as exc:  # noqa: BLE001 - degradar sin tumbar el turno
            logger.warning("Error al generar embeddings: %s", exc)
            return None

    async def embed_one(self, text: str) -> list[float] | None:
        vectors = await self.embed([text])
        return vectors[0] if vectors else None

    # ------------------------------------------------------------------
    # Micro-clasificador con Structured Outputs (zona gris 0.72 - 0.84)
    # ------------------------------------------------------------------
    def _schema(self, sistemas: list[str]) -> dict[str, Any]:
        return {
            "name": "clasificacion_intencion",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "sistema": {"type": "string", "enum": sistemas},
                    "intencion": {"type": "string", "enum": list(TIPOS_INTENCION)},
                    "confianza": {"type": "number"},
                },
                "required": ["sistema", "intencion", "confianza"],
                "additionalProperties": False,
            },
        }

    def _intent_schema(self, intents: list[dict[str, str]]) -> dict[str, Any]:
        pairs = list({
            (item["sistema"], item["texto"]): {
                "sistema": item["sistema"], "texto": item["texto"]
            }
            for item in intents
        }.values())
        return {
            "name": "clasificacion_intencion",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "sistema": {"type": "string", "enum": sorted({p["sistema"] for p in pairs})},
                    "frase": {"type": "string", "enum": [p["texto"] for p in pairs]},
                    "confianza": {"type": "number"},
                    "entidades": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "tipo": {"type": "string", "enum": ["aplicacion", "tema", "error", "accion"]},
                                "valor": {"type": "string"},
                            },
                            "required": ["tipo", "valor"],
                            "additionalProperties": False,
                        },
                    },
                },
                    "required": ["sistema", "frase", "confianza", "entidades"],
                "additionalProperties": False,
            },
        }

    async def classify_intent(
        self, message: str, intents: list[dict[str, str]]
    ) -> dict[str, Any] | None:
        """Selecciona una frase ancla existente y su aplicaciÃ³n, sin inventar destinos."""
        if not self.client or not intents:
            return None
        # Mantener el catÃ¡logo compacto para clasificaciÃ³n y JSON Schema.
        intents = intents[:100]
        systems = sorted({item["sistema"] for item in intents})
        catalog = "\n".join(
            f"- aplicaciÃ³n={item['sistema']} | categorÃ­a={item.get('tipo_intencion', '')} "
            f"| tema={item.get('destino_titulo', '')} | ejemplo={item['texto']}"
            for item in intents
        )
        messages = [
            {"role": "system", "content": (
                _SYSTEM_PROMPT + " Prioriza el significado del problema. "
                "Identifica la intenciÃ³n principal, aplicaciÃ³n, tema y entidades mencionadas. "
                "Elige una frase del catÃ¡logo; nunca inventes aplicaciÃ³n ni ruta. "
                "Si la consulta es de acceso sin aplicaciÃ³n explÃ­cita, elige Keycloak."
            )},
            {"role": "user", "content": (
                f"CatÃ¡logo de intenciones y aplicaciones:\n{catalog}\n"
                f"Consulta: {message}\n"
                "Clasifica como error_bloqueo un fallo, bloqueo o error; como "
                "solicitud_accion una acciÃ³n que la persona quiere realizar; "
                "como duda_operativa una pregunta de uso/ubicaciÃ³n/significado. "
                "Devuelve entidades encontradas y confianza calibrada."
            )},
        ]
        try:
            response = await self.client.chat.completions.create(
                model=self.intent_model,
                messages=messages,
                temperature=0,
                max_tokens=self.settings.llm_max_tokens,
                response_format={
                    "type": "json_schema",
                    "json_schema": self._intent_schema(intents),
                },
            )
            data = json.loads(response.choices[0].message.content or "{}")
            phrase = str(data.get("frase", ""))
            system = str(data.get("sistema", ""))
            if not any(item["texto"] == phrase and item["sistema"] == system for item in intents):
                return None
            confidence = max(0.0, min(1.0, float(data.get("confianza", 0.0))))
            entities = data.get("entidades") or []
            normalized_entities = [
                {"tipo": str(item.get("tipo", "")), "valor": str(item.get("valor", ""))[:100]}
                for item in entities
                if isinstance(item, dict)
                and item.get("tipo") in {"aplicacion", "tema", "error", "accion"}
                and item.get("valor")
            ][:8]
            return {
                "sistema": system,
                "frase": phrase,
                "confianza": confidence,
                "entidades": normalized_entities,
            }
        except Exception as exc:  # noqa: BLE001
            logger.warning("Error clasificando intenciÃ³n desde catÃ¡logo: %s", exc)
            return None

    async def classify(
        self, message: str, sistemas: list[str]
    ) -> dict[str, Any] | None:
        """Extrae {sistema, intencion, confianza} con el mÃ­nimo de tokens posible."""
        if not self.client or not sistemas:
            return None

        user_prompt = (
            f"Sistemas disponibles: {', '.join(sistemas)}\n"
            f"Tipos de intencion: {', '.join(TIPOS_INTENCION)}\n"
            f"Consulta del usuario: {message}\n"
            "Asigna error_bloqueo a problemas de acceso o inicio de sesion. "
            "Si la plataforma es incierta y la consulta es de acceso, usa keycloak."
        )
        messages = [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]
        try:
            try:
                response = await self.client.chat.completions.create(
                    model=self.intent_model,
                    messages=messages,
                    temperature=0,
                    max_tokens=self.settings.llm_max_tokens,
                    response_format={
                        "type": "json_schema",
                        "json_schema": self._schema(sistemas),
                    },
                )
            except Exception:  # proveedores sin soporte de json_schema
                response = await self.client.chat.completions.create(
                    model=self.intent_model,
                    messages=messages,
                    temperature=0,
                    max_tokens=self.settings.llm_max_tokens,
                    response_format={"type": "json_object"},
                )
            content = response.choices[0].message.content or ""
            data = json.loads(content)
            return self._validate(data, sistemas)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Error en el micro-clasificador: %s", exc)
            return None

    async def guide_troubleshooting(
        self,
        user_message: str,
        node: dict,
        history: list[dict[str, str]] | None = None,
    ) -> str | None:
        """Guía el diagnóstico usando el nodo y extractos del manual asociado."""
        if not self.client or not user_message.strip():
            return None
        source = (node.get("respuesta_texto") or "").strip()
        manual_text = _manual_context(
            node.get("manual_url"), f"{node.get('titulo', '')} {user_message}"
        )
        if manual_text:
            source += "\n\nExtractos pertinentes del manual:\n" + manual_text
        messages = [
            {"role": "system", "content": (
                "Eres Andy, asistente de mesa de ayuda. Guía paso a paso usando únicamente el "
                "material de referencia. Pregunta una sola cosa concreta si falta un dato y da "
                "una acción por vez cuando dependa del resultado. No inventes botones, URL ni "
                "políticas. Nunca pidas contraseñas ni códigos de autenticación. Transforma el "
                "manual en instrucciones breves, sin enviarlo a leer. Si falta información, dilo "
                "y ofrece escalar a soporte. Máximo 130 palabras."
            )},
            {"role": "user", "content": (
                f"Referencia ({node.get('titulo', '')}):\n{source[:9000]}\n\n"
                f"Mensajes recientes:\n{_format_history(history or [])}\n\n"
                f"Consulta actual: {user_message}"
            )},
        ]
        try:
            response = await self.client.chat.completions.create(
                model=self.guide_model, messages=messages,
                temperature=0.2, max_tokens=220,
            )
            answer = (response.choices[0].message.content or "").strip()
            return answer[:1800] if answer else None
        except Exception as exc:  # noqa: BLE001
            logger.warning("Error generando guía de diagnóstico: %s", exc)
            return None
    @staticmethod
    def _validate(data: Any, sistemas: list[str]) -> dict[str, Any] | None:
        if not isinstance(data, dict):
            return None
        sistema = str(data.get("sistema", "")).strip()
        intencion = str(data.get("intencion", "")).strip()
        if sistema not in sistemas or intencion not in TIPOS_INTENCION:
            return None
        try:
            confianza = float(data.get("confianza", 0.0))
        except (TypeError, ValueError):
            return None
        return {
            "sistema": sistema,
            "intencion": intencion,
            "confianza": max(0.0, min(1.0, confianza)),
        }


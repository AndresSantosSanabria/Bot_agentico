"""Fachada de IA multi-proveedor (capa de aplicación).

Comunica el router con el backend activo (`LLMBackend`, puerto de dominio)
sin conocer al proveedor: OpenAI-compatible (OpenAI, Azure, DeepSeek,
LM Studio), Ollama o Anthropic. El backend lo construye la fábrica
inyectada desde el composition root (`BackendFactory`). Cualquier error de
red/API se absorbe aquí y el sistema degrada de forma honesta al árbol
determinista (Nivel 0) sin tumbar el turno.

También mantiene la lógica de guía IA sobre manuales .pptx (extracción de
extractos pertinentes) y los prompts de micro-clasificación.
"""
from __future__ import annotations

import json
import logging
import re
import zipfile
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree
from typing import Any

from app.core.config import get_settings
from app.domain.entities import Nodo
from app.domain.ports import BackendFactory, LLMBackend

logger = logging.getLogger(__name__)


def _format_history(history: list[dict[str, str]]) -> str:
    return "\n".join(
        f"{item.get('role', 'usuario')}: {str(item.get('content', ''))[:500]}"
        for item in history[-6:]
    ) or "(sin mensajes anteriores)"


def _manual_path(manual_url: str | None) -> Path | None:
    """Resuelve `/manuales/<fichero>.pptx` contra `Settings.manuals_dir`.

    Se queda sólo con el basename, así que una URL manipulada no puede salir
    del directorio de manuales.
    """
    if not manual_url or not manual_url.startswith("/manuales/"):
        return None
    filename = Path(manual_url.split("?", 1)[0]).name
    if not filename:
        return None
    base = Path(get_settings().manuals_dir)
    if not base.is_absolute():
        base = Path.cwd() / base
    return base / filename


@lru_cache(maxsize=32)
def _extract_manual_paragraphs(path_str: str, mtime: float) -> tuple[str, ...]:
    """Extrae los párrafos de un PPTX. Cache acotado; `mtime` invalida al re-subir."""
    paragraphs: list[str] = []
    try:
        with zipfile.ZipFile(path_str) as archive:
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
    except (OSError, KeyError, zipfile.BadZipFile, ElementTree.ParseError, TypeError) as exc:
        logger.warning("No se pudo leer el manual %s: %s", path_str, exc)
        return ()
    return tuple(paragraphs)


def _manual_context(manual_url: str | None, query: str = "") -> str:
    """Extrae texto de una presentación PPTX local y devuelve párrafos pertinentes."""
    path = _manual_path(manual_url)
    if path is None:
        return ""
    if not path.is_file():
        logger.warning(
            "Manual ausente: %s (directorio configurado: %s). "
            "Coloca el .pptx en ese directorio para activar la guía IA.",
            path.name,
            path.parent,
        )
        return ""
    try:
        mtime = path.stat().st_mtime
    except OSError as exc:
        logger.warning("No se pudo leer el manual %s: %s", path, exc)
        return ""
    paragraphs = list(_extract_manual_paragraphs(str(path), mtime))
    if not paragraphs:
        return ""
    terms = set(re.findall(r"[a-záéíóúñ0-9]{4,}", query.lower()))
    ranked = sorted(
        enumerate(paragraphs),
        key=lambda pair: sum(term in pair[1].lower() for term in terms),
        reverse=True,
    )
    return "\n".join(text for _, text in ranked[:10])[:6500]

_SYSTEM_PROMPT = (
    "Eres un clasificador de intenciones de una mesa de ayuda institucional. "
    "Recibes una consulta de usuario y debes clasificarla en el sistema "
    "(plataforma) correcto y el tipo de intencion. Todo problema general de "
    "inicio de sesion, autenticacion, acceso o credenciales corresponde a "
    "keycloak, salvo que el usuario mencione claramente otra aplicacion. "
    "Devuelve unicamente el JSON solicitado, sin texto adicional."
)


class AIProvider:
    """Fachada async sobre el backend activo; nunca lanza errores al orquestador."""

    def __init__(self, factory: BackendFactory) -> None:
        self.settings = get_settings()
        self._factory = factory
        self._backend: LLMBackend | None = None
        self.provider = self.settings.ai_provider
        self.embedding_model = self.settings.embedding_model
        self.intent_model = self.settings.llm_model
        self.guide_model = self.settings.llm_model
        self.configure(self.settings.ai_environment_key)

    def configure(
        self,
        api_key: str | None,
        *,
        provider: str | None = None,
        base_url: str | None = None,
        embedding_model: str | None = None,
        intent_model: str | None = None,
        guide_model: str | None = None,
    ) -> None:
        """(Re)construye el backend activo; lo usa el panel sin reiniciar."""
        self.provider = (provider or self.settings.ai_provider or "openai").strip().lower()
        self.embedding_model = embedding_model or self.settings.embedding_model
        self.intent_model = intent_model or self.settings.llm_model
        self.guide_model = guide_model or self.settings.llm_model
        if self.provider == "anthropic":
            # El panel guarda modelos GPT por defecto: para Anthropic se
            # sustituyen por el modelo Claude configurado en el entorno.
            if self.intent_model.startswith("gpt-"):
                self.intent_model = self.settings.anthropic_model
            if self.guide_model.startswith("gpt-"):
                self.guide_model = self.settings.anthropic_model
        self._backend = self._factory(
            self.provider,
            (api_key or "").strip() or None,
            (base_url or "").strip() or None,
        )

    @property
    def enabled(self) -> bool:
        return self._backend is not None

    @property
    def backend_name(self) -> str:
        """Nombre del backend activo (para logs y diagnóstico)."""
        return self._backend.name if self._backend else "ninguno"

    async def _chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str,
        temperature: float,
        max_tokens: int,
        json_schema: dict[str, Any] | None = None,
    ) -> str | None:
        """Una sola llamada al backend; cualquier fallo degrada a None."""
        if self._backend is None:
            return None
        try:
            return await self._backend.chat(
                messages=messages,
                model=model,
                temperature=temperature,
                max_tokens=max_tokens,
                json_schema=json_schema,
            )
        except Exception as exc:  # noqa: BLE001 - degradar sin tumbar el turno
            logger.warning(
                "Error llamando al backend '%s': %s", self.backend_name, exc
            )
            return None

    # ------------------------------------------------------------------
    # Embeddings (Nivel 1)
    # ------------------------------------------------------------------
    async def embed(self, texts: list[str]) -> list[list[float]] | None:
        """Vectoriza textos. Devuelve None si el proveedor no los soporta/cae."""
        if self._backend is None or not self._backend.supports_embeddings or not texts:
            return None
        try:
            return await self._backend.embed(list(texts), model=self.embedding_model)
        except Exception as exc:  # noqa: BLE001 - degradar sin tumbar el turno
            logger.warning("Error al generar embeddings: %s", exc)
            return None

    async def embed_one(self, text: str) -> list[float] | None:
        vectors = await self.embed([text])
        return vectors[0] if vectors else None

    # ------------------------------------------------------------------
    # Micro-clasificador con Structured Outputs (zona gris 0.72 - 0.84)
    # ------------------------------------------------------------------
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
        """Selecciona una frase ancla existente y su aplicación, sin inventar destinos."""
        if self._backend is None or not intents:
            return None
        # Mantener el catálogo compacto para clasificación y JSON Schema.
        intents = intents[:100]
        catalog = "\n".join(
            f"- aplicación={item['sistema']} | categoría={item.get('tipo_intencion', '')} "
            f"| tema={item.get('destino_titulo', '')} | ejemplo={item['texto']}"
            for item in intents
        )
        messages = [
            {"role": "system", "content": (
                _SYSTEM_PROMPT + " Prioriza el significado del problema. "
                "Identifica la intención principal, aplicación, tema y entidades mencionadas. "
                "Elige una frase del catálogo; nunca inventes aplicación ni ruta. "
                "Si la consulta es de acceso sin aplicación explícita, elige Keycloak."
            )},
            {"role": "user", "content": (
                f"Catálogo de intenciones y aplicaciones:\n{catalog}\n"
                f"Consulta: {message}\n"
                "Clasifica como error_bloqueo un fallo, bloqueo o error; como "
                "solicitud_accion una acción que la persona quiere realizar; "
                "como duda_operativa una pregunta de uso/ubicación/significado. "
                "Devuelve entidades encontradas y confianza calibrada."
            )},
        ]
        content = await self._chat(
            messages,
            model=self.intent_model,
            temperature=0,
            max_tokens=self.settings.llm_max_tokens,
            json_schema=self._intent_schema(intents),
        )
        if content is None:
            return None
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            return None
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

    async def guide_troubleshooting(
        self,
        user_message: str,
        node: Nodo,
        history: list[dict[str, str]] | None = None,
    ) -> str | None:
        """Guía el diagnóstico usando el nodo y extractos del manual asociado."""
        if self._backend is None or not user_message.strip():
            return None
        source = (node.respuesta_texto or "").strip()
        manual_text = _manual_context(node.manual_url, f"{node.titulo} {user_message}")
        if manual_text:
            source += "\n\nExtractos pertinentes del manual:\n" + manual_text
        messages = [
            {"role": "system", "content": (
                "Eres Andi, asistente de mesa de ayuda. Guía paso a paso usando únicamente el "
                "material de referencia. Pregunta una sola cosa concreta si falta un dato y da "
                "una acción por vez cuando dependa del resultado. No inventes botones, URL ni "
                "políticas. Nunca pidas contraseñas ni códigos de autenticación. Transforma el "
                "manual en instrucciones breves, sin enviarlo a leer. Si falta información, dilo "
                "y ofrece escalar a soporte. Máximo 130 palabras."
            )},
            {"role": "user", "content": (
                f"Referencia ({node.titulo}):\n{source[:9000]}\n\n"
                f"Mensajes recientes:\n{_format_history(history or [])}\n\n"
                f"Consulta actual: {user_message}"
            )},
        ]
        answer = (
            await self._chat(
                messages,
                model=self.guide_model,
                temperature=0.2,
                max_tokens=220,
            )
            or ""
        ).strip()
        return answer[:1800] if answer else None

    async def answer_from_documents(self, question: str, context: str) -> str | None:
        """Respuesta RAG: sólo puede afirmar información presente en el contexto."""
        answer = await self._chat([
            {"role": "system", "content": "Eres Andi. Responde únicamente con la información de los documentos recuperados. Si no alcanza, dilo claramente. No inventes procesos, enlaces ni políticas. No busques ni sugieras buscar información en internet; esta es una base de conocimiento cerrada. Sé breve y útil."},
            {"role": "user", "content": f"Documentos recuperados:\n{context[:8500]}\n\nPregunta: {question}"},
        ], model=self.guide_model, temperature=0.1, max_tokens=350)
        return answer.strip()[:2200] if answer else None

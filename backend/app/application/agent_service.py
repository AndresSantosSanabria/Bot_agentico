"""Agente de fuente cerrada: sólo responde con la herramienta RAG local.

No tiene navegador ni herramientas externas. Si `buscar_documentos` no
recupera evidencia suficiente, devuelve ``None`` para que el orquestador
solicite una aclaración en vez de inventar o buscar fuera de la base.
"""
from __future__ import annotations

from app.application.ai_provider import AIProvider
from app.application.knowledge_service import KnowledgeService


class AgentService:
    """No ejecuta acciones externas; su única herramienta es buscar_documentos."""

    def __init__(self, knowledge: KnowledgeService, ai: AIProvider) -> None:
        self.knowledge = knowledge
        self.ai = ai

    async def answer(self, question: str) -> tuple[str, list[str]] | None:
        sources = await self.knowledge.search(question)
        if not sources:
            return None
        context = "\n\n".join(f"[{item['filename']} #{item['chunk_index'] + 1}] {item['content']}" for item in sources)
        answer = await self.ai.answer_from_documents(question, context)
        if not answer:
            return None
        return answer, list(dict.fromkeys(str(item["filename"]) for item in sources))

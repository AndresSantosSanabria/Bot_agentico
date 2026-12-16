"""Ingesta y herramienta de búsqueda de la base documental RAG."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

from pypdf import PdfReader
import numpy as np

from app.application.ai_provider import AIProvider
from app.core.config import get_settings
from app.domain.ports import DocumentRepo

_ALLOWED = {".txt", ".md", ".pdf", ".docx"}


def _chunks(text: str, size: int = 1200, overlap: int = 160) -> list[str]:
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    result: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            cut = max(text.rfind(". ", start, end), text.rfind(" ", start, end))
            end = cut + 1 if cut > start + 300 else end
        part = text[start:end].strip()
        if part:
            result.append(part)
        # El último fragmento ya llegó al final. Sin esta salida el solapamiento
        # volvería a recorrer carácter por carácter el tramo final y duplicaría
        # cientos de fragmentos.
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return result


def _read_document(path: Path) -> str:
    if path.suffix.lower() in {".txt", ".md"}:
        return path.read_text(encoding="utf-8", errors="replace")
    if path.suffix.lower() == ".pdf":
        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    with zipfile.ZipFile(path) as archive:
        xml = ElementTree.fromstring(archive.read("word/document.xml"))
        return " ".join((node.text or "").strip() for node in xml.iter() if node.tag.endswith("}t"))


class KnowledgeService:
    """La herramienta `buscar_documentos`: ingesta y recuperación semántica."""

    def __init__(self, documents: DocumentRepo, ai: AIProvider) -> None:
        self.documents = documents
        self.ai = ai
        root = Path(get_settings().documents_dir)
        self.root = root if root.is_absolute() else Path.cwd() / root

    async def ingest_file(self, filename: str, content: bytes) -> int:
        safe_name = Path(filename).name
        suffix = Path(safe_name).suffix.lower()
        if not safe_name or suffix not in _ALLOWED:
            raise ValueError("Formato no permitido. Usa PDF, DOCX, TXT o MD.")
        if len(content) > 15 * 1024 * 1024:
            raise ValueError("El documento supera el límite de 15 MB.")
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / safe_name
        path.write_bytes(content)
        chunks = _chunks(_read_document(path))
        if not chunks:
            raise ValueError("No se pudo extraer texto del documento.")
        await self.documents.replace_document(safe_name, chunks)
        return len(chunks)

    async def sync_directory(self) -> dict:
        """Indexa documentos nuevos copiados directamente a DOCUMENTS_DIR.

        Los archivos ya indexados se preservan para no pagar embeddings en
        cada reinicio; para reemplazarlos se usa la carga del panel.
        """
        self.root.mkdir(parents=True, exist_ok=True)
        existing = {str(row["filename"]) for row in await self.documents.list_documents()}
        indexed = 0
        for path in self.root.iterdir():
            if path.is_file() and path.name not in existing and path.suffix.lower() in _ALLOWED:
                chunks = _chunks(_read_document(path))
                if chunks:
                    await self.documents.replace_document(path.name, chunks)
                    indexed += 1
        embeddings = await self.sync_embeddings()
        return {**embeddings, "documentos": indexed}

    async def sync_embeddings(self, batch_size: int = 64) -> dict:
        if not self.ai.enabled:
            return {"sincronizadas": 0, "pendientes": len(await self.documents.pending_chunks()), "detalle": "Proveedor IA no configurado"}
        done = 0
        while batch := await self.documents.pending_chunks(batch_size):
            vectors = await self.ai.embed([str(row["content"]) for row in batch])
            if not vectors:
                break
            for row, vector in zip(batch, vectors):
                await self.documents.save_embedding(str(row["id"]), vector)
                done += 1
        pending = len(await self.documents.pending_chunks(100000))
        return {"sincronizadas": done, "pendientes": pending, "detalle": "ok" if not pending else "quedan pendientes"}

    async def search(self, query: str) -> list[dict]:
        vector = await self.ai.embed_one(query)
        if vector is None:
            return []
        return [row for row in await self.documents.search_similar(np.asarray(vector, dtype=np.float32)) if float(row["similitud"]) >= 0.58]

"""Índice pgvector de documentos cargados por el administrador."""
from __future__ import annotations

from typing import Any, Mapping, Sequence
import uuid

import asyncpg
import numpy as np


class PgDocumentRepo:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def replace_document(self, filename: str, chunks: Sequence[str]) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("DELETE FROM documentos_rag WHERE filename = $1", filename)
                await conn.executemany(
                    "INSERT INTO documentos_rag (filename, chunk_index, content) VALUES ($1, $2, $3)",
                    [(filename, index, text) for index, text in enumerate(chunks)],
                )

    async def pending_chunks(self, limit: int = 500) -> Sequence[Mapping[str, Any]]:
        rows = await self._pool.fetch("SELECT id, content FROM documentos_rag WHERE embedding IS NULL ORDER BY created_at LIMIT $1", limit)
        return [dict(row) for row in rows]

    async def save_embedding(self, chunk_id: str, vector: list[float]) -> None:
        await self._pool.execute("UPDATE documentos_rag SET embedding = $1, updated_at = now() WHERE id = $2", np.asarray(vector, dtype=np.float32), uuid.UUID(chunk_id))

    async def search_similar(self, embedding: np.ndarray, limit: int = 6) -> Sequence[Mapping[str, Any]]:
        rows = await self._pool.fetch("SELECT filename, chunk_index, content, 1 - (embedding <=> $1::vector) AS similitud FROM documentos_rag WHERE embedding IS NOT NULL ORDER BY embedding <=> $1::vector LIMIT $2", embedding.astype(np.float32), limit)
        return [dict(row) for row in rows]

    async def list_documents(self) -> Sequence[Mapping[str, Any]]:
        rows = await self._pool.fetch("SELECT filename, count(*)::int AS chunks, count(embedding)::int AS vectorizados FROM documentos_rag GROUP BY filename ORDER BY filename")
        return [dict(row) for row in rows]

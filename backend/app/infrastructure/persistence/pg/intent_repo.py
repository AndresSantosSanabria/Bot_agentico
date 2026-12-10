"""Repositorio de frases ancla (agregado `Intencion`, Nivel 1 + embeddings)."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

import asyncpg
import numpy as np

from app.domain.entities import Intencion
from app.infrastructure.persistence.pg import _common as sql

_INTENCION_COLS = (
    "id, texto, sistema, tipo_intencion, nodo_destino_id, "
    "(embedding IS NOT NULL) AS tiene_embedding, created_at, updated_at"
)


class PgIntentRepo:
    """Implementación Postgres del puerto `IntentRepo`."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    # ------------------------------------------------------------------
    # CRUD (devuelven la entidad `Intencion`)
    # ------------------------------------------------------------------
    async def get(self, intencion_id: str) -> Intencion | None:
        uid = sql.to_uuid(intencion_id)
        if uid is None:
            return None
        rec = await self._pool.fetchrow(
            f"SELECT {_INTENCION_COLS} FROM intenciones_ancla WHERE id = $1", uid
        )
        return sql.entity(Intencion, rec)

    async def list(
        self,
        sistema: str | None = None,
        sistemas: Sequence[str] | None = None,
        *,
        limit: int = sql.DEFAULT_PAGE_SIZE,
        offset: int = 0,
    ) -> Sequence[Intencion]:
        base = f"SELECT {_INTENCION_COLS} FROM intenciones_ancla "
        if sistema:
            records = await self._pool.fetch(
                base + "WHERE sistema = $1 ORDER BY created_at DESC LIMIT $2 OFFSET $3",
                sistema,
                limit,
                offset,
            )
        elif sistemas is not None:
            records = await self._pool.fetch(
                base
                + "WHERE sistema = ANY($1::text[]) ORDER BY sistema ASC, created_at DESC "
                "LIMIT $2 OFFSET $3",
                list(sistemas),
                limit,
                offset,
            )
        else:
            records = await self._pool.fetch(
                base + "ORDER BY sistema ASC, created_at DESC LIMIT $1 OFFSET $2",
                limit,
                offset,
            )
        return [sql.entity(Intencion, r) for r in records]

    async def count(
        self, sistema: str | None = None, sistemas: Sequence[str] | None = None
    ) -> int:
        base = "SELECT count(*) FROM intenciones_ancla "
        if sistema:
            return int(await self._pool.fetchval(base + "WHERE sistema = $1", sistema) or 0)
        if sistemas is not None:
            return int(
                await self._pool.fetchval(
                    base + "WHERE sistema = ANY($1::text[])", list(sistemas)
                )
                or 0
            )
        return int(await self._pool.fetchval(base) or 0)

    async def create(self, data: Mapping[str, Any]) -> Intencion:
        rec = await self._pool.fetchrow(
            f"""
            INSERT INTO intenciones_ancla (texto, sistema, tipo_intencion, nodo_destino_id)
            VALUES ($1, $2, $3, $4)
            RETURNING {_INTENCION_COLS}
            """,
            data["texto"],
            data.get("sistema"),
            data["tipo_intencion"],
            data["nodo_destino_id"],
        )
        return sql.entity(Intencion, rec)

    async def update(
        self, intencion_id: str, fields: Mapping[str, Any]
    ) -> Intencion | None:
        uid = sql.to_uuid(intencion_id)
        if uid is None or not fields:
            return None
        payload = dict(fields)
        # Cambiar el texto invalida el embedding: se re-vectoriza después.
        if "texto" in payload:
            payload["embedding"] = None
        set_clause, values = sql.set_clause(payload, sql.INTENTION_UPDATABLE_COLUMNS)
        rec = await self._pool.fetchrow(
            f"UPDATE intenciones_ancla SET {set_clause} WHERE id = ${len(values) + 1} "
            f"RETURNING {_INTENCION_COLS}",
            *values,
            uid,
        )
        return sql.entity(Intencion, rec)

    async def delete(self, intencion_id: str) -> bool:
        uid = sql.to_uuid(intencion_id)
        if uid is None:
            return False
        status = await self._pool.execute(
            "DELETE FROM intenciones_ancla WHERE id = $1", uid
        )
        return status.endswith("1")

    async def ensure_phrase(
        self, text: str, system: str, intent_type: str, node_id: str
    ) -> int:
        """Inserta una frase semilla si falta, sin duplicar al reiniciar."""
        status = await self._pool.execute(
            """
            INSERT INTO intenciones_ancla (texto, sistema, tipo_intencion, nodo_destino_id)
            SELECT $1, $2, $3, $4
            WHERE NOT EXISTS (
                SELECT 1 FROM intenciones_ancla
                WHERE lower(texto) = lower($1) AND sistema = $2
            )
            """,
            text,
            system,
            intent_type,
            node_id,
        )
        return 1 if status.endswith("1") else 0

    async def reassign_phrases(
        self, texts: Sequence[str], system: str, intent_type: str, node_id: str
    ) -> int:
        """Repara frases que versiones anteriores sembraron con otro sistema."""
        status = await self._pool.execute(
            """
            UPDATE intenciones_ancla
            SET sistema = $2, tipo_intencion = $3, nodo_destino_id = $4,
                updated_at = now()
            WHERE lower(texto) = ANY($1::text[])
            """,
            [t.lower() for t in texts],
            system,
            intent_type,
            node_id,
        )
        return int(status.split()[-1]) if status.split() else 0

    # ------------------------------------------------------------------
    # Proyecciones de enrutado (columnas calculadas: no son entidades)
    # ------------------------------------------------------------------
    async def find_exact(self, normalized_text: str) -> Mapping[str, Any] | None:
        """Coincidencia exacta normalizada entre frase de usuario y destino válido."""
        rec = await self._pool.fetchrow(
            """
            SELECT sistema, tipo_intencion, nodo_destino_id, texto
            FROM intenciones_ancla
            WHERE lower(btrim(translate(texto, 'áéíóúüñ', 'aeiouun'))) = $1
              AND sistema IS NOT NULL
              AND tipo_intencion <> 'ambiguo'
            ORDER BY created_at ASC
            LIMIT 1
            """,
            normalized_text,
        )
        return sql.row(rec)

    async def find_lexical(self, normalized_text: str) -> Mapping[str, Any] | None:
        """Respaldo sin IA: compara tokens útiles contra el catálogo."""
        records = await self._pool.fetch(
            """
            SELECT sistema, tipo_intencion, nodo_destino_id, texto
            FROM intenciones_ancla
            WHERE sistema IS NOT NULL AND tipo_intencion <> 'ambiguo'
            ORDER BY created_at ASC
            """
        )
        stop_words = {
            "como", "que", "por", "para", "una", "uno", "unos", "unas", "con", "del",
            "los", "las", "les", "me", "mi", "no", "el", "la", "de", "en", "un",
            "puedo", "tengo", "necesito", "quiero", "ayuda", "porfavor", "favor",
        }
        query_tokens = set(normalized_text.split()) - stop_words
        if not query_tokens:
            return None
        best: dict | None = None
        best_score = 0.0
        for record in records:
            phrase_tokens = set(record["texto"].lower().split()) - stop_words
            if not phrase_tokens:
                continue
            overlap = len(query_tokens & phrase_tokens)
            score = overlap / len(query_tokens | phrase_tokens)
            if score > best_score:
                best, best_score = dict(record), score
        if best and best_score >= 0.5:
            best["similitud"] = best_score
            return best
        return None

    async def find_by_phrase(
        self, system: str, phrase: str
    ) -> Mapping[str, Any] | None:
        rec = await self._pool.fetchrow(
            """
            SELECT sistema, tipo_intencion, nodo_destino_id
            FROM intenciones_ancla
            WHERE sistema = $1 AND texto = $2
            LIMIT 1
            """,
            system,
            phrase,
        )
        return sql.row(rec)

    async def search_similar(
        self, embedding: np.ndarray, limit: int = 8
    ) -> Sequence[Mapping[str, Any]]:
        """Similitud coseno en pgvector (índice HNSW) contra las frases ancla."""
        records = await self._pool.fetch(
            """
            SELECT id, texto, sistema, tipo_intencion, nodo_destino_id,
                   1 - (embedding <=> $1::vector) AS similitud
            FROM intenciones_ancla
            WHERE embedding IS NOT NULL
            ORDER BY embedding <=> $1::vector
            LIMIT $2
            """,
            embedding.astype(np.float32),
            limit,
        )
        return sql.rows(records)

    async def top_routes(
        self, embedding: np.ndarray, limit: int = 2
    ) -> Sequence[Mapping[str, Any]]:
        records = await self._pool.fetch(
            """
            SELECT sistema, tipo_intencion, nodo_destino_id,
                   1 - (embedding <=> $1::vector) AS similitud
            FROM intenciones_ancla
            WHERE embedding IS NOT NULL AND sistema IS NOT NULL
            ORDER BY embedding <=> $1::vector
            LIMIT $2
            """,
            embedding.astype(np.float32),
            limit,
        )
        return sql.rows(records)

    async def catalog(self, limit: int = 250) -> Sequence[Mapping[str, Any]]:
        """Catálogo de frases ancla con rutas válidas para clasificar consultas."""
        records = await self._pool.fetch(
            """
            SELECT ia.texto, ia.sistema, ia.tipo_intencion, ia.nodo_destino_id,
                   n.titulo AS destino_titulo
            FROM intenciones_ancla ia
            JOIN nodos_flujo n ON n.id = ia.nodo_destino_id
            WHERE ia.sistema IS NOT NULL AND ia.sistema <> 'global'
              AND ia.tipo_intencion <> 'ambiguo'
            ORDER BY ia.sistema, ia.created_at
            LIMIT $1
            """,
            limit,
        )
        return sql.rows(records)

    # ------------------------------------------------------------------
    # Vectorización
    # ------------------------------------------------------------------
    async def pending_embeddings(
        self, limit: int = 500
    ) -> Sequence[Mapping[str, Any]]:
        records = await self._pool.fetch(
            "SELECT id, texto FROM intenciones_ancla WHERE embedding IS NULL "
            "ORDER BY created_at ASC LIMIT $1",
            limit,
        )
        return sql.rows(records)

    async def count_pending_embeddings(self) -> int:
        return int(
            await self._pool.fetchval(
                "SELECT count(*) FROM intenciones_ancla WHERE embedding IS NULL"
            )
            or 0
        )

    async def save_embedding(self, intencion_id: str, vector: list[float]) -> None:
        uid = sql.to_uuid(intencion_id)
        if uid is None:
            return
        await self._pool.execute(
            "UPDATE intenciones_ancla SET embedding = $1, updated_at = now() WHERE id = $2",
            np.asarray(vector, dtype=np.float32),
            uid,
        )

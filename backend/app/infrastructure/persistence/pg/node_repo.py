"""Repositorio de nodos del árbol determinista (agregado `Nodo`, Nivel 0)."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

import asyncpg

from app.domain.entities import Nodo
from app.infrastructure.persistence.pg import _common as sql


class PgNodeRepo:
    """Implementación Postgres del puerto `NodeRepo`."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def get(self, node_id: str) -> Nodo | None:
        rec = await self._pool.fetchrow(
            f"SELECT {sql.NODE_COLUMNS} FROM nodos_flujo WHERE id = $1", node_id
        )
        return sql.entity(Nodo, rec)

    async def list(
        self,
        sistema: str | None = None,
        sistemas: Sequence[str] | None = None,
        *,
        limit: int = sql.DEFAULT_PAGE_SIZE,
        offset: int = 0,
    ) -> Sequence[Nodo]:
        """`sistema` filtra exacto; `sistemas` aplica un IN (RBAC editor)."""
        if sistema:
            records = await self._pool.fetch(
                f"SELECT {sql.NODE_COLUMNS} FROM nodos_flujo WHERE sistema = $1 "
                "ORDER BY es_clarificacion ASC, id ASC LIMIT $2 OFFSET $3",
                sistema,
                limit,
                offset,
            )
        elif sistemas is not None:
            records = await self._pool.fetch(
                f"SELECT {sql.NODE_COLUMNS} FROM nodos_flujo "
                "WHERE sistema = ANY($1::text[]) "
                "ORDER BY sistema ASC, id ASC LIMIT $2 OFFSET $3",
                list(sistemas),
                limit,
                offset,
            )
        else:
            records = await self._pool.fetch(
                f"SELECT {sql.NODE_COLUMNS} FROM nodos_flujo "
                "ORDER BY sistema ASC, id ASC LIMIT $1 OFFSET $2",
                limit,
                offset,
            )
        return [sql.entity(Nodo, r) for r in records]

    async def count(
        self, sistema: str | None = None, sistemas: Sequence[str] | None = None
    ) -> int:
        """Total de nodos del filtro activo (cabecera `X-Total-Count`)."""
        if sistema:
            return int(
                await self._pool.fetchval(
                    "SELECT count(*) FROM nodos_flujo WHERE sistema = $1", sistema
                )
                or 0
            )
        if sistemas is not None:
            return int(
                await self._pool.fetchval(
                    "SELECT count(*) FROM nodos_flujo WHERE sistema = ANY($1::text[])",
                    list(sistemas),
                )
                or 0
            )
        return int(await self._pool.fetchval("SELECT count(*) FROM nodos_flujo") or 0)

    async def create(self, data: Mapping[str, Any]) -> Nodo:
        rec = await self._pool.fetchrow(
            f"""
            INSERT INTO nodos_flujo
                (id, sistema, titulo, respuesta_texto, manual_url, palabras_clave,
                 requiere_agente, es_clarificacion, botones)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::jsonb)
            RETURNING {sql.NODE_COLUMNS}
            """,
            data["id"],
            data["sistema"],
            data["titulo"],
            data["respuesta_texto"],
            data.get("manual_url"),
            data.get("palabras_clave") or [],
            data.get("requiere_agente", False),
            data.get("es_clarificacion", False),
            sql.dumps(data.get("botones") or []),
        )
        return sql.entity(Nodo, rec)

    async def update(self, node_id: str, fields: Mapping[str, Any]) -> Nodo | None:
        if not fields:
            return await self.get(node_id)
        payload = dict(fields)
        if "botones" in payload:
            payload["botones"] = sql.dumps(payload["botones"])
        set_clause, values = sql.set_clause(payload, sql.NODE_UPDATABLE_COLUMNS)
        rec = await self._pool.fetchrow(
            f"UPDATE nodos_flujo SET {set_clause} WHERE id = ${len(values) + 1} "
            f"RETURNING {sql.NODE_COLUMNS}",
            *values,
            node_id,
        )
        return sql.entity(Nodo, rec)

    async def delete(self, node_id: str) -> bool:
        status = await self._pool.execute("DELETE FROM nodos_flujo WHERE id = $1", node_id)
        return status.endswith("1")

    async def existing_ids(self, node_ids: Sequence[str]) -> set[str]:
        """Subconjunto que existe realmente (validación de botonera)."""
        if not node_ids:
            return set()
        records = await self._pool.fetch(
            "SELECT id FROM nodos_flujo WHERE id = ANY($1::text[])", list(node_ids)
        )
        return {record["id"] for record in records}

    async def referencing(self, node_id: str) -> list[str]:
        """Nodos cuya botonera apunta a `node_id` (impide botones colgantes)."""
        records = await self._pool.fetch(
            """
            SELECT n.id FROM nodos_flujo n
            WHERE n.botones IS NOT NULL
              AND EXISTS (
                  SELECT 1 FROM jsonb_array_elements(n.botones) AS boton
                  WHERE boton->>'next_node_id' = $1
              )
            ORDER BY n.id
            """,
            node_id,
        )
        return [record["id"] for record in records]

    async def systems(self) -> list[str]:
        records = await self._pool.fetch(
            "SELECT DISTINCT sistema FROM nodos_flujo ORDER BY sistema ASC"
        )
        return [r["sistema"] for r in records]

    async def welcome(self, sistema: str | None = None) -> Nodo | None:
        """Saludo global (widget para todo). Respaldo histórico por plataforma."""
        node = await self.get("bienvenida_global")
        if node:
            return node
        if sistema:
            for candidate in (f"{sistema}_bienvenida", f"{sistema}_menu"):
                node = await self.get(candidate)
                if node:
                    return node
            rec = await self._pool.fetchrow(
                f"SELECT {sql.NODE_COLUMNS} FROM nodos_flujo "
                "WHERE sistema = $1 AND NOT es_clarificacion "
                "ORDER BY created_at ASC LIMIT 1",
                sistema,
            )
            if rec:
                return sql.entity(Nodo, rec)
        return await self.get("clarificacion_global")

    async def find_by_keyword(
        self, normalized_message: str, sistema: str | None = None
    ) -> Nodo | None:
        """Nivel 0: coincidencia EXACTA de palabra clave (sin acentos, minúsculas).

        Si la sesión tiene `sistema_activo`, esa plataforma gana; después
        `global` y por último el resto.
        """
        rec = await self._pool.fetchrow(
            f"""
            SELECT {sql.NODE_COLUMNS}
            FROM nodos_flujo, unnest(palabras_clave) AS kw
            WHERE lower(btrim(kw)) = $1
            ORDER BY CASE WHEN sistema = $2 THEN 0
                          WHEN sistema = 'global' THEN 1
                          ELSE 2 END ASC, created_at ASC
            LIMIT 1
            """,
            normalized_message,
            sistema,
        )
        return sql.entity(Nodo, rec)

    # ------------------------------------------------------------------
    # Semillas que se re-aplican en cada arranque (datos, no DDL)
    # ------------------------------------------------------------------
    async def ensure_global_conversation_nodes(self) -> None:
        """Crea o restablece bienvenida y aclaración general."""
        await self._pool.execute(
            """
            INSERT INTO nodos_flujo
                (id, sistema, titulo, respuesta_texto, manual_url, palabras_clave,
                 requiere_agente, es_clarificacion, botones)
            VALUES
                ('bienvenida_global', 'global', '¡Hola, un gusto saludarte! Soy Andi',
                 '¿Cómo te puedo ayudar el día de hoy? Puedo orientarte con dudas, inquietudes o sobre el uso de las aplicaciones de la Secretaría de Transformación Digital. Cuéntame qué necesitas con tus propias palabras.',
                 NULL, ARRAY['hola','holi','buenas','buenos dias','buenas tardes','buenas noches','hey','saludos'],
                 FALSE, FALSE, '[]'::jsonb),
                ('clarificacion_global', 'global', '¿Me cuentas un poco más?',
                 'Quiero orientarte bien. ¿En qué aplicación o módulo estabas y qué intentabas hacer? Si aparece un mensaje de error, puedes copiarlo aquí.',
                 NULL, ARRAY[]::text[], FALSE, TRUE, '[]'::jsonb)
            ON CONFLICT (id) DO UPDATE SET
                sistema = EXCLUDED.sistema,
                titulo = EXCLUDED.titulo,
                respuesta_texto = EXCLUDED.respuesta_texto,
                manual_url = EXCLUDED.manual_url,
                palabras_clave = EXCLUDED.palabras_clave,
                requiere_agente = EXCLUDED.requiere_agente,
                es_clarificacion = EXCLUDED.es_clarificacion,
                botones = EXCLUDED.botones,
                updated_at = now()
            """
        )

    async def ensure_supervisa_login_node(self) -> None:
        """Mantiene la guía de acceso de Supervisa clara en instalaciones existentes."""
        await self._pool.execute(
            """
            UPDATE nodos_flujo
            SET titulo = 'Revisemos tu acceso a Supervisa',
                respuesta_texto = $1,
                palabras_clave = ARRAY[
                    'supervisa no entra', 'no puedo entrar a supervisa',
                    'supervisa caido', 'no me puedo loguear en supervisa',
                    'no puedo iniciar sesion en supervisa'
                ],
                updated_at = now()
            WHERE id = 'supervisa_login'
            """,
            "Para identificar la causa, ¿qué mensaje o código de error aparece en pantalla? "
            "Por ejemplo: ‘usuario o contraseña incorrectos’, ‘cuenta bloqueada’, ‘acceso denegado/403’ "
            "o una página que no carga.\n\n"
            "Mientras me confirmas, revisa esto:\n"
            "1. Confirma que estás usando tu cuenta institucional y que no haya espacios al escribirla.\n"
            "2. Si el mensaje indica contraseña incorrecta, usa ‘No recuerdo mi contraseña’ para recuperarla.\n"
            "3. Si indica cuenta bloqueada, deja de intentar y solicita el desbloqueo a soporte.\n"
            "4. Si aparece 403 o ‘acceso denegado’, puede faltar un permiso; pide al administrador que revise tu perfil.\n"
            "5. Si la página queda cargando, actualízala o prueba en una ventana privada.\n\n"
            "Copia aquí el texto exacto del error (sin compartir tu contraseña) y te indico el paso adecuado.",
        )
        await self._pool.execute(
            """
            UPDATE nodos_flujo
            SET respuesta_texto = $1, updated_at = now()
            WHERE id = 'supervisa_ticket'
            """,
            "Puedo orientarte para preparar el reporte, pero este chat no crea tickets automáticamente. "
            "Para registrarlo, usa el canal oficial de la mesa de servicio. Incluye un título breve, "
            "qué ocurrió, desde cuándo y a quién afecta. No incluyas contraseñas ni códigos. "
            "Si el caso es de inicio de sesión, indica también el mensaje de Keycloak que aparece.",
        )
        # No hay manual de Supervisa en el repositorio; retirar URLs de ejemplo.
        await self._pool.execute(
            """
            UPDATE nodos_flujo
            SET manual_url = NULL, updated_at = now()
            WHERE sistema = 'supervisa'
              AND manual_url LIKE 'https://docs.example.org/%'
            """
        )

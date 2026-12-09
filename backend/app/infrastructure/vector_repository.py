"""Consultas SQL/pgvector y CRUD administrativo (capa de datos única).

Todas las funciones son async y reciben el pool de asyncpg como primer
argumento. El tipo `vector` está registrado por `database.init_pool`.
"""
from __future__ import annotations

import uuid

import asyncpg
import numpy as np

NODE_COLUMNS = (
    "id, sistema, titulo, respuesta_texto, manual_url, palabras_clave, "
    "requiere_agente, es_clarificacion, botones, created_at, updated_at"
)


# ======================================================================
# Helpers
# ======================================================================
def _rows(records: list[asyncpg.Record]) -> list[dict]:
    return [dict(r) for r in records]


def _row(record: asyncpg.Record | None) -> dict | None:
    return dict(record) if record else None


def _set_clause(fields: dict) -> tuple[str, list]:
    """Construye `SET col=$1, col=$2, ..., updated_at=now()` de forma segura."""
    cols: list[str] = []
    values: list = []
    for i, (key, value) in enumerate(fields.items(), start=1):
        cols.append(f"{key}=${i}")
        values.append(value)
    cols.append("updated_at=now()")
    return ", ".join(cols), values


def _to_uuid(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        return None


# ======================================================================
# Usuarios del panel (RBAC)
# ======================================================================
async def get_user_by_username(pool: asyncpg.Pool, username: str) -> dict | None:
    rec = await pool.fetchrow(
        "SELECT * FROM usuarios_panel WHERE username = $1", username
    )
    return _row(rec)


async def get_user_by_id(pool: asyncpg.Pool, user_id: str) -> dict | None:
    uid = _to_uuid(user_id)
    if uid is None:
        return None
    rec = await pool.fetchrow("SELECT * FROM usuarios_panel WHERE id = $1", uid)
    return _row(rec)


async def list_users(pool: asyncpg.Pool) -> list[dict]:
    records = await pool.fetch(
        "SELECT * FROM usuarios_panel ORDER BY activo DESC, username ASC"
    )
    return _rows(records)


async def count_users(pool: asyncpg.Pool) -> int:
    return int(await pool.fetchval("SELECT count(*) FROM usuarios_panel") or 0)


async def create_user(
    pool: asyncpg.Pool,
    *,
    username: str,
    password_hash: str,
    nombre: str,
    rol: str,
    sistemas_permitidos: list[str],
) -> dict:
    rec = await pool.fetchrow(
        """
        INSERT INTO usuarios_panel
            (username, password_hash, nombre, rol, sistemas_permitidos, activo)
        VALUES ($1, $2, $3, $4, $5, TRUE)
        RETURNING *
        """,
        username,
        password_hash,
        nombre,
        rol,
        sistemas_permitidos,
    )
    return dict(rec)


async def update_user(pool: asyncpg.Pool, user_id: str, fields: dict) -> dict | None:
    uid = _to_uuid(user_id)
    if uid is None or not fields:
        return None
    set_clause, values = _set_clause(fields)
    rec = await pool.fetchrow(
        f"UPDATE usuarios_panel SET {set_clause} WHERE id = ${len(values) + 1} "
        "AND activo = TRUE RETURNING *",
        *values,
        uid,
    )
    return _row(rec)


async def soft_delete_user(pool: asyncpg.Pool, user_id: str) -> dict | None:
    """Baja lógica: el usuario queda inactivo y su token deja de ser válido."""
    uid = _to_uuid(user_id)
    if uid is None:
        return None
    rec = await pool.fetchrow(
        "UPDATE usuarios_panel SET activo = FALSE, updated_at = now() "
        "WHERE id = $1 RETURNING *",
        uid,
    )
    return _row(rec)


async def ensure_seed_user(
    pool: asyncpg.Pool,
    *,
    username: str,
    password_hash: str,
    nombre: str,
) -> None:
    """Crea el administrador inicial si la tabla está vacía (solo primer arranque)."""
    exists = await pool.fetchval(
        "SELECT 1 FROM usuarios_panel WHERE username = $1", username
    )
    if exists:
        return
    await pool.execute(
        """
        INSERT INTO usuarios_panel
            (username, password_hash, nombre, rol, sistemas_permitidos, activo)
        VALUES ($1, $2, $3, 'admin', '{}', TRUE)
        ON CONFLICT (username) DO NOTHING
        """,
        username,
        password_hash,
        nombre,
    )


# ======================================================================
# Nodos del árbol determinista (respuestas quemadas)
# ======================================================================
async def list_nodos(
    pool: asyncpg.Pool,
    sistema: str | None = None,
    sistemas: list[str] | None = None,
) -> list[dict]:
    """Lista nodos. `sistema` filtra exacto; `sistemas` aplica un IN (RBAC editor)."""
    if sistema:
        records = await pool.fetch(
            f"SELECT {NODE_COLUMNS} FROM nodos_flujo WHERE sistema = $1 "
            "ORDER BY es_clarificacion ASC, id ASC",
            sistema,
        )
    elif sistemas is not None:
        records = await pool.fetch(
            f"SELECT {NODE_COLUMNS} FROM nodos_flujo WHERE sistema = ANY($1::text[]) "
            "ORDER BY sistema ASC, id ASC",
            sistemas,
        )
    else:
        records = await pool.fetch(
            f"SELECT {NODE_COLUMNS} FROM nodos_flujo ORDER BY sistema ASC, id ASC"
        )
    return _rows(records)


async def get_nodo(pool: asyncpg.Pool, node_id: str) -> dict | None:
    rec = await pool.fetchrow(
        f"SELECT {NODE_COLUMNS} FROM nodos_flujo WHERE id = $1", node_id
    )
    return _row(rec)


async def create_nodo(pool: asyncpg.Pool, data: dict) -> dict:
    rec = await pool.fetchrow(
        f"""
        INSERT INTO nodos_flujo
            (id, sistema, titulo, respuesta_texto, manual_url, palabras_clave,
             requiere_agente, es_clarificacion, botones)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9::jsonb)
        RETURNING {NODE_COLUMNS}
        """,
        data["id"],
        data["sistema"],
        data["titulo"],
        data["respuesta_texto"],
        data.get("manual_url"),
        data.get("palabras_clave") or [],
        data.get("requiere_agente", False),
        data.get("es_clarificacion", False),
        _dumps(data.get("botones") or []),
    )
    return dict(rec)


async def update_nodo(pool: asyncpg.Pool, node_id: str, fields: dict) -> dict | None:
    if not fields:
        return await get_nodo(pool, node_id)
    if "botones" in fields:
        fields["botones"] = _dumps(fields["botones"])
    set_clause, values = _set_clause(fields)
    rec = await pool.fetchrow(
        f"UPDATE nodos_flujo SET {set_clause} WHERE id = ${len(values) + 1} "
        f"RETURNING {NODE_COLUMNS}",
        *values,
        node_id,
    )
    return _row(rec)


async def delete_nodo(pool: asyncpg.Pool, node_id: str) -> bool:
    status = await pool.execute("DELETE FROM nodos_flujo WHERE id = $1", node_id)
    return status.endswith("1")


async def list_sistemas(pool: asyncpg.Pool) -> list[str]:
    records = await pool.fetch(
        "SELECT DISTINCT sistema FROM nodos_flujo ORDER BY sistema ASC"
    )
    return [r["sistema"] for r in records]


async def ensure_global_conversation_nodes(pool: asyncpg.Pool) -> None:
    """Crea o actualiza bienvenida y aclaración general en bases persistentes."""
    await pool.execute(
        """
        INSERT INTO nodos_flujo
            (id, sistema, titulo, respuesta_texto, manual_url, palabras_clave,
             requiere_agente, es_clarificacion, botones)
        VALUES
            ('bienvenida_global', 'global', '¡Hola, un gusto saludarte! Soy Andy',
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


async def ensure_supervisa_login_node(pool: asyncpg.Pool) -> None:
    """Mantiene la guía de acceso de Supervisa clara en instalaciones existentes."""
    await pool.execute(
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
    await pool.execute(
        """
        UPDATE nodos_flujo
        SET respuesta_texto = $1,
            updated_at = now()
        WHERE id = 'supervisa_ticket'
        """,
        "Puedo orientarte para preparar el reporte, pero este chat no crea tickets automáticamente. "
        "Para registrarlo, usa el canal oficial de la mesa de servicio. Incluye un título breve, "
        "qué ocurrió, desde cuándo y a quién afecta. No incluyas contraseñas ni códigos. "
        "Si el caso es de inicio de sesión, indica también el mensaje de Keycloak que aparece.",
    )
    # No hay manual de Supervisa en el repositorio; retirar URLs de ejemplo.
    await pool.execute(
        """
        UPDATE nodos_flujo
        SET manual_url = NULL, updated_at = now()
        WHERE sistema = 'supervisa'
          AND manual_url LIKE 'https://docs.example.org/%'
        """
    )


async def get_welcome_node(pool: asyncpg.Pool, sistema: str | None = None) -> dict | None:
    """Nodo de bienvenida general: SIEMPRE el saludo global (widget para todo).

    Respaldo histórico si el nodo global no está sembrado:
    {sistema}_bienvenida -> {sistema}_menu -> primer nodo del sistema -> global.
    """
    node = await get_nodo(pool, "bienvenida_global")
    if node:
        return node
    if sistema:
        for candidate in (f"{sistema}_bienvenida", f"{sistema}_menu"):
            node = await get_nodo(pool, candidate)
            if node:
                return node
        rec = await pool.fetchrow(
            f"SELECT {NODE_COLUMNS} FROM nodos_flujo "
            "WHERE sistema = $1 AND NOT es_clarificacion ORDER BY created_at ASC LIMIT 1",
            sistema,
        )
        if rec:
            return dict(rec)
    return await get_nodo(pool, "clarificacion_global")


async def list_aplicaciones(pool: asyncpg.Pool) -> list[dict]:
    """Aplicaciones mapeadas (sistemas con nodos) y su nodo de entrada.

    Excluye el ámbito 'global' (es el hub, no una aplicación). La botonera
    de la bienvenida se construye con esto: refleja en vivo la cantidad de
    aplicaciones mapeadas en el panel.
    """
    rows = await pool.fetch(
        "SELECT id, sistema FROM nodos_flujo "
        "WHERE sistema <> 'global' AND NOT es_clarificacion "
        "ORDER BY sistema ASC, created_at ASC"
    )
    por_sistema: dict[str, list[str]] = {}
    for r in rows:
        por_sistema.setdefault(r["sistema"], []).append(r["id"])
    apps = []
    for sistema, ids in por_sistema.items():
        entrada = f"{sistema}_menu"
        if entrada not in ids:
            entrada = f"{sistema}_bienvenida"
        if entrada not in ids:
            entrada = ids[0]
        apps.append({"sistema": sistema, "entrada": entrada})
    return apps


async def find_by_keyword(
    pool: asyncpg.Pool, normalized_message: str, sistema: str | None = None
) -> dict | None:
    """Nivel 0: coincidencia EXACTA de palabra clave (sin acentos, en minúsculas).

    Si la sesión tiene `sistema_activo`, los nodos de esa plataforma ganan;
    después el ámbito 'global' (saludo general) y por último el resto.
    """
    rec = await pool.fetchrow(
        f"""
        SELECT {NODE_COLUMNS}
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
    return _row(rec)


async def find_exact_intent(pool: asyncpg.Pool, normalized_text: str) -> dict | None:
    """Coincidencia exacta normalizada entre frase de usuario y destino válido."""
    rec = await pool.fetchrow(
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
    return _row(rec)


async def find_lexical_intent(pool: asyncpg.Pool, normalized_text: str) -> dict | None:
    """Respaldo sin IA: compara tokens útiles contra frases del catálogo."""
    records = await pool.fetch(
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
    best = None
    best_score = 0.0
    for row in records:
        phrase_tokens = set(row["texto"].lower().split()) - stop_words
        if not phrase_tokens:
            continue
        overlap = len(query_tokens & phrase_tokens)
        score = overlap / len(query_tokens | phrase_tokens)
        if score > best_score:
            best, best_score = dict(row), score
    if best and best_score >= 0.5:
        best["similitud"] = best_score
        return best
    return None


# ======================================================================
# Intenciones / frases ancla (pgvector)
# ======================================================================
async def list_intenciones(
    pool: asyncpg.Pool,
    sistema: str | None = None,
    sistemas: list[str] | None = None,
) -> list[dict]:
    base = (
        "SELECT id, texto, sistema, tipo_intencion, nodo_destino_id, "
        "(embedding IS NOT NULL) AS tiene_embedding, created_at, updated_at "
        "FROM intenciones_ancla "
    )
    if sistema:
        records = await pool.fetch(
            base + "WHERE sistema = $1 ORDER BY created_at DESC", sistema
        )
    elif sistemas is not None:
        records = await pool.fetch(
            base + "WHERE sistema = ANY($1::text[]) ORDER BY sistema ASC, created_at DESC",
            sistemas,
        )
    else:
        records = await pool.fetch(base + "ORDER BY sistema ASC, created_at DESC")
    return _rows(records)


async def get_intencion(pool: asyncpg.Pool, intencion_id: str) -> dict | None:
    uid = _to_uuid(intencion_id)
    if uid is None:
        return None
    rec = await pool.fetchrow(
        "SELECT id, texto, sistema, tipo_intencion, nodo_destino_id, "
        "(embedding IS NOT NULL) AS tiene_embedding, created_at, updated_at "
        "FROM intenciones_ancla WHERE id = $1",
        uid,
    )
    return _row(rec)


async def create_intencion(pool: asyncpg.Pool, data: dict) -> dict:
    rec = await pool.fetchrow(
        """
        INSERT INTO intenciones_ancla (texto, sistema, tipo_intencion, nodo_destino_id)
        VALUES ($1, $2, $3, $4)
        RETURNING id, texto, sistema, tipo_intencion, nodo_destino_id,
                  (embedding IS NOT NULL) AS tiene_embedding, created_at, updated_at
        """,
        data["texto"],
        data.get("sistema"),
        data["tipo_intencion"],
        data["nodo_destino_id"],
    )
    return dict(rec)


async def ensure_intent_phrase(
    pool: asyncpg.Pool,
    text: str,
    system: str,
    intent_type: str,
    node_id: str,
) -> int:
    """Inserta una frase semilla si falta, sin duplicar datos al reiniciar."""
    status = await pool.execute(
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


async def update_intencion(pool: asyncpg.Pool, intencion_id: str, fields: dict) -> dict | None:
    uid = _to_uuid(intencion_id)
    if uid is None or not fields:
        return None
    # Cambiar el texto invalida el embedding: se re-vectoriza después.
    if "texto" in fields:
        fields["embedding"] = None
    set_clause, values = _set_clause(fields)
    rec = await pool.fetchrow(
        f"UPDATE intenciones_ancla SET {set_clause} WHERE id = ${len(values) + 1} "
        "RETURNING id, texto, sistema, tipo_intencion, nodo_destino_id, "
        "(embedding IS NOT NULL) AS tiene_embedding, created_at, updated_at",
        *values,
        uid,
    )
    return _row(rec)


async def delete_intencion(pool: asyncpg.Pool, intencion_id: str) -> bool:
    uid = _to_uuid(intencion_id)
    if uid is None:
        return False
    status = await pool.execute("DELETE FROM intenciones_ancla WHERE id = $1", uid)
    return status.endswith("1")


async def pending_embeddings(pool: asyncpg.Pool, limit: int = 500) -> list[dict]:
    records = await pool.fetch(
        "SELECT id, texto FROM intenciones_ancla WHERE embedding IS NULL "
        "ORDER BY created_at ASC LIMIT $1",
        limit,
    )
    return _rows(records)


async def count_pending_embeddings(pool: asyncpg.Pool) -> int:
    return int(
        await pool.fetchval(
            "SELECT count(*) FROM intenciones_ancla WHERE embedding IS NULL"
        )
        or 0
    )


async def save_embedding(pool: asyncpg.Pool, intencion_id: str, vector: list[float]) -> None:
    uid = _to_uuid(intencion_id)
    if uid is None:
        return
    await pool.execute(
        "UPDATE intenciones_ancla SET embedding = $1, updated_at = now() WHERE id = $2",
        np.asarray(vector, dtype=np.float32),
        uid,
    )


async def search_similar(
    pool: asyncpg.Pool,
    embedding: np.ndarray,
    limit: int = 8,
) -> list[dict]:
    """Similitud coseno en pgvector (índice HNSW) contra las frases ancla."""
    records = await pool.fetch(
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
    return _rows(records)


async def find_route_for_llm(
    pool: asyncpg.Pool, sistema: str | None, tipo_intencion: str
) -> str | None:
    """Resuelve {sistema, intencion} del micro-clasificador a un nodo destino."""
    rec = await pool.fetchrow(
        """
        SELECT nodo_destino_id FROM intenciones_ancla
        WHERE sistema IS NOT DISTINCT FROM $1 AND tipo_intencion = $2
        ORDER BY created_at ASC LIMIT 1
        """,
        sistema,
        tipo_intencion,
    )
    return rec["nodo_destino_id"] if rec else None


async def find_best_intent_route(
    pool: asyncpg.Pool, embedding: np.ndarray
) -> dict | None:
    """Devuelve la frase ancla más cercana, incluyendo su aplicación e intención."""
    rec = await pool.fetchrow(
        """
        SELECT sistema, tipo_intencion, nodo_destino_id,
               1 - (embedding <=> $1::vector) AS similitud
        FROM intenciones_ancla
        WHERE embedding IS NOT NULL AND sistema IS NOT NULL
        ORDER BY embedding <=> $1::vector
        LIMIT 1
        """,
        embedding.astype(np.float32),
    )
    return _row(rec)


async def find_top_intent_routes(
    pool: asyncpg.Pool, embedding: np.ndarray, limit: int = 2
) -> list[dict]:
    records = await pool.fetch(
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
    return _rows(records)


async def get_intent_catalog(pool: asyncpg.Pool, limit: int = 250) -> list[dict]:
    """Catálogo de frases ancla con rutas válidas para clasificar consultas."""
    records = await pool.fetch(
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
    return _rows(records)


async def find_intent_by_phrase(
    pool: asyncpg.Pool, system: str, phrase: str
) -> dict | None:
    record = await pool.fetchrow(
        """
        SELECT sistema, tipo_intencion, nodo_destino_id
        FROM intenciones_ancla
        WHERE sistema = $1 AND texto = $2
        LIMIT 1
        """,
        system,
        phrase,
    )
    return _row(record)


# ======================================================================
# Normalización compartida (keywords y frases ancla)
# ======================================================================
def _dumps(value) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)

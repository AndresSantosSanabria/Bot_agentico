"""Router semántico de intenciones en cascada (embudo de ahorro de tokens).

Orden de resolución:
  1. Nivel 0  -> botón (action_id) o palabra clave exacta  ... 0 tokens LLM
  2. Nivel 1a -> embedding + similitud coseno >= alto umbral ... solo embedding
  3. Nivel 1b -> zona gris: micro-clasificador JSON económico (mín. tokens)
  4. Nivel 1c -> confianza baja: nodo de clarificación determinista

El boost contextual (+SISTEMA_BOOST) favorece frases ancla del
`sistema_activo` de la sesión cuando coincide la plataforma.
"""
from __future__ import annotations

import logging
import unicodedata
from dataclasses import dataclass

import asyncpg
import numpy as np

from app.core.config import get_settings
from app.infrastructure import vector_repository as repo
from app.services.ai_provider import AIProvider

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class RouteResult:
    """Resultado de la cascada: nodo destino + auditoría del turno."""

    node: dict
    ruta: str  # nivel_0 | vector | llm_json | clarificacion
    intencion: str | None
    confianza: float | None
    escala_a_agente: bool
    motivo: str
    entidades: list[dict[str, str]] | None = None
    requiere_aclaracion: bool = False
    contexto_acceso_pendiente: bool = False


def normalize_text(text: str) -> str:
    """Minúsculas + sin acentos + espacios colapsados (keywords y anclas)."""
    lowered = (text or "").strip().lower()
    decomposed = unicodedata.normalize("NFKD", lowered)
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(without_accents.split())


class IntentRouter:
    """Clasificador en cascada que resuelve el nodo de respuesta por turno."""

    def __init__(self, pool: asyncpg.Pool, ai: AIProvider) -> None:
        self.pool = pool
        self.ai = ai
        self.settings = get_settings()

    async def ensure_login_intents(self) -> int:
        """Actualiza frases de acceso también en bases ya existentes."""
        variants = (
            "tengo problemas al loguearme",
            "tengo problemas para iniciar sesion",
            "no puedo loguearme",
            "no puedo iniciar sesion",
            "no me deja iniciar sesion",
            "problemas para acceder a mi cuenta",
            "no puedo iniciar sesion en proyecta",
            "no puedo entrar a proyecta",
            "no me deja entrar a proyecta",
        )
        added = 0
        for phrase in variants:
            added += await repo.ensure_intent_phrase(
                self.pool, phrase, "keycloak", "error_bloqueo", "keycloak_login"
            )
        supervisa_variants = (
            "supervisa no me deja entrar",
            "no puedo loguearme en supervisa",
            "no puedo iniciar sesion en supervisa",
            "no puedo entrar a supervisa",
            "no puedo ingresar a supervisa",
            "no me deja entrar a supervisa",
        )
        for phrase in supervisa_variants:
            added += await repo.ensure_intent_phrase(
                self.pool, phrase, "supervisa", "error_bloqueo", "supervisa_login"
            )
        # Repara las frases que versiones anteriores sembraron como Keycloak.
        await self.pool.execute(
            """
            UPDATE intenciones_ancla
            SET sistema = 'supervisa', tipo_intencion = 'error_bloqueo',
                nodo_destino_id = 'supervisa_login', updated_at = now()
            WHERE lower(texto) = ANY($1::text[])
            """,
            list(supervisa_variants),
        )
        error_variants = {
            "me aparece error 403 al entrar": ("keycloak", "error_bloqueo", "keycloak_403"),
            "dice acceso denegado cuando ingreso": ("keycloak", "error_bloqueo", "keycloak_403"),
            "mi cuenta quedo bloqueada por intentos": ("keycloak", "error_bloqueo", "keycloak_2fa_bloqueo"),
            "el codigo de seis digitos no funciona": ("keycloak", "error_bloqueo", "keycloak_2fa_codigo_invalido"),
            "no puedo escanear el codigo qr": ("keycloak", "error_bloqueo", "keycloak_2fa_escanear"),
            "olvide mi contrasena institucional": ("keycloak", "duda_operativa", "keycloak_password"),
            "quiero hablar con un agente": ("supervisa", "solicitud_accion", "supervisa_ticket"),
            "necesito que soporte revise mi caso": ("supervisa", "solicitud_accion", "supervisa_ticket"),
        }
        for phrase, (system, intent, destination) in error_variants.items():
            added += await repo.ensure_intent_phrase(
                self.pool, phrase, system, intent, destination
            )
        return added

    # ==================================================================
    # Cascada principal
    # ==================================================================
    async def route(
        self,
        message: str,
        session: dict,
        action_id: str | None = None,
    ) -> RouteResult:
        # El mensaje debe identificar la aplicación por su contenido, nunca por
        # un sistema heredado o preseleccionado en la sesión.
        sistema_activo = None

        # --- Nivel 0: clic en botón (acción determinista) ---
        if action_id:
            node = await repo.get_nodo(self.pool, action_id)
            if node:
                return self._hit(node, "nivel_0", "accion_boton")
            logger.info("action_id inexistente: %s", action_id)

        # --- Bienvenida: turno vacío (el widget envía "" al abrir) ---
        if not message:
            node = await repo.get_welcome_node(self.pool, sistema_activo)
            return self._hit(node, "nivel_0", "bienvenida")

        normalized = normalize_text(message)
        if self._is_greeting(normalized) and not self._is_access_intent(normalized):
            node = await repo.get_welcome_node(self.pool)
            if node:
                return self._hit(node, "nivel_0", "saludo")

        prior = session.get("contexto_intencion") or {}
        if prior.get("consulta_pendiente"):
            original = prior.get("mensaje_original", "")
            if prior.get("tipo") == "diagnostico_acceso":
                app = self._explicit_system(normalized)
                error_node = self._access_error_node(normalized)
                if app or error_node:
                    target = error_node or "keycloak_login"
                    node = await repo.get_nodo(self.pool, target)
                    if node:
                        return self._hit(
                            node, "nivel_0", "error_bloqueo",
                            motivo="aclaracion_diagnostico_acceso",
                        )
            if prior.get("tipo") == "acceso" and self._explicit_system(normalized):
                clarified_system = self._explicit_system(normalized)
                login_node_id = {
                    "keycloak": "keycloak_login",
                    "supervisa": "keycloak_login",
                    "proyecta": "keycloak_login",
                }.get(clarified_system)
                node = await repo.get_nodo(self.pool, login_node_id) if login_node_id else None
                if node:
                    return self._hit(
                        node,
                        "nivel_0",
                        "error_bloqueo",
                        motivo=f"aclaracion_aplicacion_{clarified_system}",
                    )
            message = f"{original} {message}".strip()
            normalized = normalize_text(message)
            session.pop("contexto_intencion", None)

        # Supervisa tiene su propio diagnóstico de acceso. No enviar estas
        # consultas al flujo compartido de inicio de sesión de Keycloak.
        if self._explicit_system(normalized) == "supervisa" and self._is_access_intent(normalized):
            node = await repo.get_nodo(self.pool, "supervisa_login")
            if node:
                return self._hit(node, "nivel_0", "error_bloqueo", motivo="acceso_supervisa")

        # Priorizar frases ancla exactas antes de keywords generales como
        # "inicio" o "buenas", que pueden existir en flujos de una aplicación.
        exact = await repo.find_exact_intent(self.pool, normalized)
        if exact:
            node = await repo.get_nodo(self.pool, exact["nodo_destino_id"])
            if node:
                return self._hit(
                    node, "nivel_0", exact["tipo_intencion"], motivo="frase_ancla_exacta"
                )

        # --- Nivel 0: palabra clave exacta ---
        node = await repo.find_by_keyword(
            self.pool, normalized, sistema_activo
        )
        if node:
            return self._hit(node, "nivel_0", "palabra_clave")

        explicit_system = self._explicit_system(normalized)
        error_node = self._access_error_node(normalized)
        if error_node:
            node = await repo.get_nodo(self.pool, error_node)
            if node:
                result = self._hit(node, "nivel_0", "error_bloqueo")
                result.motivo = f"diagnostico_{error_node}"
                return result

        access_intent = self._is_access_intent(normalized)
        if access_intent:
            node = await repo.get_nodo(self.pool, "keycloak_login")
            if node:
                has_app = explicit_system is not None
                has_error = any(term in normalized for term in (
                    "error", "codigo", "bloque", "403", "denegado", "incorrect", "rechaz", "pantalla"
                ))
                if not has_app or not has_error:
                    session["contexto_intencion"] = {
                        "consulta_pendiente": True,
                        "tipo": "diagnostico_acceso",
                        "mensaje_original": message,
                    }
                    clarify = await self._clarify("keycloak", "falta_dato_acceso")
                    clarify.node = dict(clarify.node)
                    clarify.node["titulo"] = "Revisemos tu inicio de sesión"
                    clarify.node["respuesta_texto"] = (
                        "Todos los aplicativos usan Keycloak para iniciar sesión. "
                        "¿En cuál aplicación ocurre y qué mensaje o código de error aparece? "
                        "Por ejemplo: contraseña incorrecta, cuenta bloqueada, código inválido o 403."
                    )
                    return clarify
                result = self._hit(node, "nivel_0", "error_bloqueo")
                result.intencion = "error_bloqueo"
                result.motivo = (
                    "autenticacion_keycloak_compartida"
                    if explicit_system
                    else "autenticacion_keycloak"
                )
                return result

        # --- Nivel 1: router semántico por embedding ---
        if not self.ai.enabled:
            lexical = await repo.find_lexical_intent(self.pool, normalized)
            if lexical:
                result = await self._route_matched_intent(
                    lexical,
                    "nivel_0",
                    confidence=float(lexical.get("similitud") or 0.0),
                    reason="coincidencia_lexica_local",
                )
                if result:
                    return result
            return await self._clarify(sistema_activo, "proveedor_ia_no_configurado")

        vector = await self.ai.embed_one(message)
        if vector is None:
            lexical = await repo.find_lexical_intent(self.pool, normalized)
            if lexical:
                result = await self._route_matched_intent(
                    lexical,
                    "nivel_0",
                    confidence=float(lexical.get("similitud") or 0.0),
                    reason="coincidencia_lexica_respaldo",
                )
                if result:
                    return result
            return await self._clarify(sistema_activo, "error_generando_embedding")

        vector_array = np.asarray(vector, dtype=np.float32)
        candidates = await repo.search_similar(self.pool, vector_array, limit=8)
        top_matches = await repo.find_top_intent_routes(self.pool, vector_array, limit=2)
        if not candidates and not top_matches:
            lexical = await repo.find_lexical_intent(self.pool, normalized)
            if lexical:
                result = await self._route_matched_intent(
                    lexical,
                    "nivel_0",
                    confidence=float(lexical.get("similitud") or 0.0),
                    reason="coincidencia_lexica_sin_embeddings",
                )
                if result:
                    return result
            return await self._clarify(sistema_activo, "sin_intenciones_vectorizadas")

        score, best = self._scored_best(candidates, sistema_activo) if candidates else (0.0, {})
        matched = top_matches[0] if top_matches else None

        # Las frases ancla vectorizadas contienen la combinación precisa
        # de aplicación e intención; usarlas evita enrutar al primer nodo
        # arbitrario del sistema cuando hay varias áreas de soporte.
        if matched and float(matched["similitud"]) >= self.settings.vector_gray_low_threshold:
            if self._is_confident_match(top_matches, matched):
                result = await self._route_matched_intent(matched, "vector")
                if result:
                    return result

        # El clasificador elige entre intenciones/destinos realmente existentes,
        # no entre nombres de aplicaciones sin contexto.
        if self.ai.enabled:
            catalog = await repo.get_intent_catalog(self.pool)
            classification = await self.ai.classify_intent(message, catalog)
            if classification and classification["confianza"] >= 0.65:
                selected = await repo.find_intent_by_phrase(
                    self.pool, classification["sistema"], classification["frase"]
                )
                if selected:
                    if selected["tipo_intencion"] == "ambiguo":
                        clarify = await self._clarify(
                            selected.get("sistema"), "intencion_ambigua", classification["confianza"]
                        )
                        clarify.entidades = classification.get("entidades", [])
                        return clarify
                    result = await self._route_matched_intent(
                        selected,
                        "llm_json",
                        confidence=classification["confianza"],
                        reason="clasificacion_catalogo_intenciones",
                    )
                    if result:
                        result.entidades = classification.get("entidades", [])
                        return result

        # 1a. Confianza alta: respuesta quemada directa (0 tokens de LLM)
        # 1b. Zona gris sin frase ancla suficiente
        if score >= self.settings.vector_gray_low_threshold:
            return await self._clarify(None, "zona_gris_sin_ruta", score)

        # 1c. Confianza baja: clarificación determinista con botones rápidos
        return await self._clarify(None, "confianza_baja", score)

    # ==================================================================
    # Auto-vectorización inicial / sincronización desde el panel
    # ==================================================================
    async def sync_pending_embeddings(self, batch_size: int = 64) -> dict:
        """Vectoriza todas las frases ancla con embedding NULL (lote por lote)."""
        total_pending = await repo.count_pending_embeddings(self.pool)
        if not total_pending:
            return {"sincronizadas": 0, "pendientes": 0, "detalle": "sin pendientes"}
        if not self.ai.enabled:
            return {
                "sincronizadas": 0,
                "pendientes": total_pending,
                "detalle": "OPENAI_API_KEY no configurada",
            }

        done = 0
        while True:
            batch = await repo.pending_embeddings(self.pool, limit=batch_size)
            if not batch:
                break
            vectors = await self.ai.embed([item["texto"] for item in batch])
            if not vectors:
                break
            for item, vector in zip(batch, vectors):
                await repo.save_embedding(self.pool, item["id"], vector)
                done += 1

        remaining = await repo.count_pending_embeddings(self.pool)
        return {
            "sincronizadas": done,
            "pendientes": remaining,
            "detalle": "ok" if remaining == 0 else "quedan pendientes",
        }

    # ==================================================================
    # Helpers internos
    # ==================================================================
    async def _route_matched_intent(
        self,
        matched: dict,
        route: str,
        confidence: float | None = None,
        reason: str = "frase_ancla_mas_cercana",
    ) -> RouteResult | None:
        node = await repo.get_nodo(self.pool, matched["nodo_destino_id"])
        if not node:
            return None
        score = confidence
        if score is None:
            score = float(matched.get("similitud") or 0.0)
        return self._hit(
            node,
            route,
            matched.get("tipo_intencion") or "duda_operativa",
            score,
            matched,
            motivo=reason,
        )

    @staticmethod
    def _is_greeting(text: str) -> bool:
        return text in {"hola", "holi", "buenas", "buenos dias", "buenas tardes", "buenas noches", "hey", "saludos"}

    @staticmethod
    def _access_error_node(text: str) -> str | None:
        if any(term in text for term in ("403", "forbidden", "acceso denegado", "access denied", "no autorizado")):
            return "keycloak_403"
        if any(term in text for term in ("codigo invalido", "codigo no es valido", "no acepta el codigo", "codigo rechazado", "autenticacion no es valida")):
            return "keycloak_2fa_codigo_invalido"
        if any(term in text for term in ("bloqueada", "bloqueado", "bloquearon", "intentos fallidos")):
            return "keycloak_2fa_bloqueo"
        if any(term in text for term in ("qr", "codigo qr", "escanear")):
            return "keycloak_2fa_escanear"
        if any(term in text for term in ("olvide mi contrasena", "olvide la contrasena", "no recuerdo mi clave", "restablecer contrasena")):
            return "keycloak_password"
        return None

    @staticmethod
    def _explicit_system(text: str) -> str | None:
        if any(term in text for term in ("supervisa", "mesa de servicio")):
            return "supervisa"
        if any(term in text for term in ("proyecta", "proyecto", "entregable", "gantt", "peti")):
            return "proyecta"
        if any(term in text for term in ("keycloak", "autenticador", "codigo qr", "segundo factor", "firma electronica")):
            return "keycloak"
        return None

    @staticmethod
    def _is_access_intent(text: str) -> bool:
        return any(term in text for term in (
            "login", "logue", "iniciar sesion", "entrar", "acceder", "acceso",
            "ingresar", "no me deja", "no puedo", "problema", "problemas",
            "bloque", "credencial", "contrasena", "clave",
        ))

    def _is_confident_match(self, candidates: list[dict], matched: dict) -> bool:
        scores_by_intent = sorted(
            (float(row.get("similitud") or 0.0) for row in candidates), reverse=True
        )
        if not scores_by_intent:
            return False
        top = float(matched.get("similitud") or 0.0)
        second = scores_by_intent[1] if len(scores_by_intent) > 1 else 0.0
        return top >= self.settings.vector_high_threshold or top - second >= 0.04

    @staticmethod
    def _hit(
        node: dict,
        ruta: str,
        route_reason: str,
        confianza: float | None = None,
        intent_row: dict | None = None,
        *,
        motivo: str | None = None,
    ) -> RouteResult:
        reason = motivo or route_reason
        return RouteResult(
            node=node,
            ruta=ruta,
            intencion=(
                intent_row.get("tipo_intencion")
                if intent_row
                else route_reason if route_reason in {"duda_operativa", "error_bloqueo", "solicitud_accion", "ambiguo"}
                else None
            ),
            confianza=round(float(confianza), 4) if confianza is not None else None,
            escala_a_agente=bool(node.get("requiere_agente")),
            motivo=reason,
        )

    def _scored_best(
        self, candidates: list[dict], sistema_activo: str | None
    ) -> tuple[float, dict]:
        """Aplica el boost contextual del sistema activo y devuelve el mejor."""
        best_score = -1.0
        best_row: dict = candidates[0]
        for row in candidates:
            score = float(row.get("similitud") or 0.0)
            if sistema_activo and row.get("sistema") == sistema_activo:
                score = min(1.0, score + self.settings.sistema_boost)
            if score > best_score:
                best_score, best_row = score, row
        return best_score, best_row

    async def _clarify(
        self, sistema: str | None, motivo: str, confianza: float | None = None
    ) -> RouteResult:
        """Nodo de clarificación: {sistema} -> global -> sintético de respaldo."""
        node = None
        if sistema and sistema != "global":
            node = await repo.get_nodo(self.pool, f"clarificacion_{sistema}")
        if node is None:
            node = await repo.get_nodo(self.pool, "clarificacion_global")
        if node is None:
            node = self._synthetic_clarification(sistema)
        if motivo in {"confianza_baja", "zona_gris_sin_ruta", "intencion_ambigua"}:
            node = dict(node)
            node["titulo"] = "¿Me cuentas un poco más?"
            node["respuesta_texto"] = (
                "Quiero orientarte bien. ¿En qué aplicación o módulo estabas y qué "
                "intentabas hacer? Si aparece un mensaje de error, puedes copiarlo aquí."
            )
            node["manual_url"] = None
            node["botones"] = []
        return RouteResult(
            node=node,
            ruta="clarificacion",
            intencion=None,
            confianza=round(float(confianza), 4) if confianza is not None else None,
            escala_a_agente=False,
            motivo=motivo,
            requiere_aclaracion=True,
        )

    @staticmethod
    def _synthetic_clarification(sistema: str | None) -> dict:
        """Último recurso si la base no tiene nodos sembrados."""
        return {
            "id": "clarificacion_global",
            "sistema": sistema or "global",
            "titulo": "No identifique tu necesidad",
            "respuesta_texto": (
                "No logre identificar tu necesidad con precision. "
                "Escribe tu consulta con mas detalle o contacta a un agente."
            ),
            "manual_url": None,
            "palabras_clave": [],
            "requiere_agente": False,
            "es_clarificacion": True,
            "botones": [],
        }

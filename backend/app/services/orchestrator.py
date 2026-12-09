"""Orquestador central de turnos.

Coordina sesión Redis (estado compacto, TTL 30 min), el router en cascada
y la construcción de la respuesta para el widget y el simulador.
"""
from __future__ import annotations

import logging
import uuid

from app.domain.schemas import ChatRequest, ChatResponse
from app.infrastructure import vector_repository as repo
from app.infrastructure.redis_session import SessionRepository
from app.services.intent_router import IntentRouter, RouteResult

logger = logging.getLogger(__name__)


class Orchestrator:
    """Procesa un turno completo: sesión -> cascada -> respuesta + auditoría."""

    def __init__(
        self,
        pool,
        sessions: SessionRepository,
        router: IntentRouter,
    ) -> None:
        self.pool = pool
        self.sessions = sessions
        self.router = router

    async def handle(self, payload: ChatRequest) -> ChatResponse:
        session_id = payload.session_id or str(uuid.uuid4())

        session = await self.sessions.get(session_id)
        if not isinstance(session, dict):
            session = {}

        # Contexto de plataforma (el widget aporta data-sistema al abrir)
        if payload.sistema:
            session["sistema_activo"] = payload.sistema
        session.setdefault("sistema_activo", None)
        session.setdefault("nodo_actual", None)
        session.setdefault("turnos", 0)

        message = (payload.message or "").strip()
        previous_context = session.get("contexto_intencion") or {}
        if payload.action_id:
            session.pop("contexto_intencion", None)
            session.pop("guia_manual", None)
            session.pop("guia_historial", None)
            previous_context = {}
        active_guide = session.get("guia_manual") if not payload.action_id else None
        result: RouteResult
        if active_guide and message:
            guide_node = await repo.get_nodo(self.pool, active_guide.get("node_id", ""))
            guided_text = None
            if guide_node and getattr(self.router, "ai", None) and getattr(
                self.router, "guided_ai_enabled", True
            ):
                guided_text = await self.router.ai.guide_troubleshooting(
                    message, guide_node, session.get("guia_historial", [])
                )
            if guided_text:
                guide_history = session.get("guia_historial", [])
                guide_history.extend([
                    {"role": "usuario", "content": message},
                    {"role": "Andy", "content": guided_text},
                ])
                session["guia_historial"] = guide_history[-12:]
                result = RouteResult(
                    node={**guide_node, "respuesta_texto": guided_text},
                    ruta="llm_json",
                    intencion="error_bloqueo",
                    confianza=None,
                    escala_a_agente=bool(guide_node.get("requiere_agente")),
                    motivo="guia_ia_basada_en_manual",
                )
            else:
                session.pop("guia_manual", None)
                session.pop("guia_historial", None)
                result = await self.router.route(message, session, payload.action_id)
        else:
            result = await self.router.route(message, session, payload.action_id)

        # Activar IA generativa solo en errores con un manual PPTX asociado.
        if (
            not active_guide
            and not payload.action_id
            and message
            and result.intencion == "error_bloqueo"
            and (result.node.get("manual_url") or "").startswith("/manuales/")
            and getattr(self.router, "guided_ai_enabled", True)
            and getattr(self.router, "ai", None)
        ):
            guided_text = await self.router.ai.guide_troubleshooting(message, result.node)
            if guided_text:
                result.node = {**result.node, "respuesta_texto": guided_text}
                result.ruta = "llm_json"
                result.motivo = "guia_ia_basada_en_manual"
                session["guia_manual"] = {"node_id": result.node["id"]}
                session["guia_historial"] = [
                    {"role": "usuario", "content": message},
                    {"role": "Andy", "content": guided_text},
                ]

        node = result.node

        # --- Memoria ligera: solo estado compacto en Redis ---
        session["nodo_actual"] = node["id"]
        if node.get("sistema") and node["sistema"] != "global":
            session["sistema_activo"] = node["sistema"]
        if result.node.get("id") == "keycloak_login":
            session["sistema_activo"] = "keycloak"
        session["turnos"] = int(session.get("turnos") or 0) + 1
        session["ultima_ruta"] = result.ruta
        session["ultima_intencion"] = result.intencion
        if result.requiere_aclaracion:
            session["contexto_intencion"] = {
                "consulta_pendiente": True,
                "tipo": "diagnostico_acceso" if result.motivo == "falta_dato_acceso" else "intencion",
                "pregunta": result.node.get("respuesta_texto", ""),
                "mensaje_original": (
                    previous_context.get("mensaje_original", message)
                    if previous_context.get("consulta_pendiente")
                    else message
                ),
                "turnos_pendiente": 1,
                "intencion": result.intencion or session.get("ultima_intencion"),
                "sistema": result.node.get("sistema") or "global",
            }
        elif result.contexto_acceso_pendiente:
            session["contexto_intencion"] = {
                "consulta_pendiente": True,
                "tipo": "acceso",
                "mensaje_original": message,
            }
        else:
            session.pop("contexto_intencion", None)
        await self.sessions.save(session_id, session)

        botones = [
            {"label": b.get("label", ""), "action_id": b.get("next_node_id", "")}
            for b in (node.get("botones") or [])
            if isinstance(b, dict) and b.get("next_node_id")
        ]

        reply = {
            "node_id": node["id"],
            "sistema": node.get("sistema") or "global",
            "titulo": node.get("titulo") or "",
            "texto": node.get("respuesta_texto") or "",
            "manual_url": node.get("manual_url"),
            "botones": botones,
            "requiere_agente": bool(node.get("requiere_agente")),
            "entidades": result.entidades or [],
            "requiere_aclaracion": result.requiere_aclaracion,
        }

        audit = {
            "ruta": result.ruta,
            "sistema": reply["sistema"],
            "intencion": result.intencion,
            "confianza": result.confianza,
            "escala_a_agente": bool(node.get("requiere_agente")),
            "motivo": result.motivo,
            "entidades": result.entidades or [],
            "requiere_aclaracion": result.requiere_aclaracion,
        }

        logger.info(
            "turno session=%s ruta=%s nodo=%s sistema=%s",
            session_id[:8],
            result.ruta,
            node["id"],
            reply["sistema"],
        )

        return ChatResponse(reply=reply, audit=audit, session_id=session_id)

    async def reset_session(self, session_id: str) -> None:
        """Borra el estado de una sesión (uso administrativo/simulador)."""
        await self.sessions.delete(session_id)

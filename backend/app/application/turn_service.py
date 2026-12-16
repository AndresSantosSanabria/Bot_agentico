"""Caso de uso: turno completo de chat (`TurnService`).

Coordina la sesión Redis (estado compacto, TTL 30 min, escritura optimista),
el router en cascada y la construcción de la respuesta para el widget y el
simulador. Era `services/orchestrator.py`; la FASE 3 lo formaliza como caso
de uso de la capa de aplicación.
"""
from __future__ import annotations

import logging

from app.application.intent_router import IntentRouter
from app.application.agent_service import AgentService
from app.core.session_token import issue_session_id, verify_session_id
from app.domain.entities import Nodo, SessionState
from app.domain.enums import NivelCascade
from app.domain.errors import SessionConflictError
from app.domain.events import AgentEscalationRequested, DomainEvent, TurnCompleted
from app.domain.ports import EventBus, NodeRepo, SessionStore
from app.domain.schemas import ChatRequest, ChatResponse
from app.domain.value_objects import AuditRecord, RouteResult

logger = logging.getLogger(__name__)

# Reintentos ante conflicto de versión entre turnos solapados de la misma sesión.
_MAX_TURN_ATTEMPTS = 3


class TurnService:
    """Procesa un turno completo: sesión -> cascada -> respuesta + auditoría."""

    def __init__(
        self,
        nodes: NodeRepo,
        sessions: SessionStore,
        router: IntentRouter,
        agent: AgentService | None = None,
        events: EventBus | None = None,
    ) -> None:
        self.nodes = nodes
        self.sessions = sessions
        self.router = router
        self.agent = agent
        self.events = events

    async def handle(self, payload: ChatRequest) -> ChatResponse:
        # C1: sólo se acepta un session_id firmado por nosotros; cualquier
        # valor manipulado se descarta y se emite uno nuevo.
        session_id = verify_session_id(payload.session_id) or issue_session_id()

        # Escritura optimista: si dos turnos solapan, se reintenta el turno
        # sobre la sesión ya actualizada (nunca se pisan mutuamente).
        for attempt in range(1, _MAX_TURN_ATTEMPTS + 1):
            try:
                return await self._turn(payload, session_id)
            except SessionConflictError as exc:
                logger.warning(
                    "conflicto de sesión (intento %d/%d): %s",
                    attempt,
                    _MAX_TURN_ATTEMPTS,
                    exc,
                )
                if attempt == _MAX_TURN_ATTEMPTS:
                    raise
        raise SessionConflictError(session_id, -1, None)  # pragma: no cover

    async def _turn(self, payload: ChatRequest, session_id: str) -> ChatResponse:
        session = await self.sessions.get(session_id)
        if session is None:
            session = SessionState()

        # Contexto de plataforma (el widget aporta data-sistema al abrir)
        if payload.sistema:
            session.sistema_activo = payload.sistema

        message = (payload.message or "").strip()
        previous_context = session.contexto_intencion or {}
        if payload.action_id:
            session.contexto_intencion = None
            session.guia_manual = None
            session.guia_historial = []
            previous_context = {}
        active_guide = session.guia_manual if not payload.action_id else None

        result: RouteResult
        if active_guide and message:
            guide_node = await self.nodes.get(active_guide.get("node_id", ""))
            guided_text = None
            if (
                guide_node is not None
                and self.router.ai is not None
                and self.router.guided_ai_enabled
            ):
                guided_text = await self.router.ai.guide_troubleshooting(
                    message, guide_node, session.guia_historial
                )
            if guided_text and guide_node is not None:
                session.guia_historial = (
                    [
                        *session.guia_historial,
                        {"role": "usuario", "content": message},
                        {"role": "Andi", "content": guided_text},
                    ]
                )[-12:]
                result = RouteResult(
                    node=guide_node.model_copy(update={"respuesta_texto": guided_text}),
                    ruta="llm_json",
                    intencion="error_bloqueo",
                    confianza=None,
                    escala_a_agente=bool(guide_node.requiere_agente),
                    motivo="guia_ia_basada_en_manual",
                )
            else:
                session.guia_manual = None
                session.guia_historial = []
                result = await self.router.route(message, session, payload.action_id)
        else:
            result = await self.router.route(message, session, payload.action_id)

        # Última capa: el agente usa su herramienta RAG únicamente cuando el
        # enrutador no encontró una respuesta fiable. Así no reemplaza flujos
        # institucionales ni ejecuta acciones no autorizadas.
        if (
            result.requiere_aclaracion
            and message
            and not payload.action_id
            and self.agent is not None
        ):
            agent_answer = await self.agent.answer(message)
            if agent_answer:
                text, sources = agent_answer
                result = RouteResult(
                    node=Nodo(
                        id="agent_rag", sistema="global", titulo="Respuesta basada en documentos",
                        respuesta_texto=text, botones=[],
                    ),
                    ruta="agent_rag", intencion="duda_operativa", confianza=None,
                    escala_a_agente=False, motivo="agente_buscar_documentos",
                    entidades=[{"tipo": "fuente", "valor": source} for source in sources],
                )

        # Activar IA generativa solo en errores con un manual PPTX asociado.
        if (
            not active_guide
            and not payload.action_id
            and message
            and result.intencion == "error_bloqueo"
            and (result.node.manual_url or "").startswith("/manuales/")
            and self.router.guided_ai_enabled
            and self.router.ai is not None
        ):
            guided_text = await self.router.ai.guide_troubleshooting(
                message, result.node
            )
            if guided_text:
                result.node = result.node.model_copy(
                    update={"respuesta_texto": guided_text}
                )
                result.ruta = "llm_json"
                result.motivo = "guia_ia_basada_en_manual"
                session.guia_manual = {"node_id": result.node.id}
                session.guia_historial = [
                    {"role": "usuario", "content": message},
                    {"role": "Andi", "content": guided_text},
                ]

        node: Nodo = result.node

        # --- Memoria ligera: solo estado compacto en Redis ---
        session.nodo_actual = node.id
        if node.sistema and node.sistema != "global":
            session.sistema_activo = node.sistema
        if node.id == "keycloak_login":
            session.sistema_activo = "keycloak"
        session.turnos = int(session.turnos or 0) + 1
        session.ultima_ruta = result.ruta
        session.ultima_intencion = result.intencion
        if result.requiere_aclaracion:
            session.contexto_intencion = {
                "consulta_pendiente": True,
                "tipo": "diagnostico_acceso" if result.motivo == "falta_dato_acceso" else "intencion",
                "pregunta": node.respuesta_texto or "",
                "mensaje_original": (
                    previous_context.get("mensaje_original", message)
                    if previous_context.get("consulta_pendiente")
                    else message
                ),
                "turnos_pendiente": 1,
                "intencion": result.intencion or session.ultima_intencion,
                "sistema": node.sistema or "global",
            }
        elif result.contexto_acceso_pendiente:
            session.contexto_intencion = {
                "consulta_pendiente": True,
                "tipo": "acceso",
                "mensaje_original": message,
            }
        else:
            session.contexto_intencion = None
        await self.sessions.save(session_id, session)

        botones = [
            {"label": b.get("label", ""), "action_id": b.get("next_node_id", "")}
            for b in (node.botones or [])
            if isinstance(b, dict) and b.get("next_node_id")
        ]

        reply = {
            "node_id": node.id,
            "sistema": node.sistema or "global",
            "titulo": node.titulo or "",
            "texto": node.respuesta_texto or "",
            "manual_url": node.manual_url,
            "botones": botones,
            "requiere_agente": bool(node.requiere_agente),
            "entidades": result.entidades or [],
            "requiere_aclaracion": result.requiere_aclaracion,
        }

        audit = AuditRecord(
            ruta=result.ruta,
            sistema=reply["sistema"],
            intencion=result.intencion,
            confianza=result.confianza,
            escala_a_agente=bool(node.requiere_agente),
            motivo=result.motivo,
            entidades=result.entidades or [],
            requiere_aclaracion=result.requiere_aclaracion,
        )

        logger.info(
            "turno session=%s ruta=%s nodo=%s sistema=%s",
            session_id[:8],
            result.ruta,
            node.id,
            reply["sistema"],
        )

        await self._publish(
            TurnCompleted(
                session_id=session_id,
                node_id=node.id,
                sistema=reply["sistema"],
                ruta=NivelCascade(result.ruta),
                intencion=result.intencion,
                confianza=result.confianza,
                motivo=result.motivo,
                escala_a_agente=bool(node.requiere_agente),
            )
        )
        if node.requiere_agente:
            await self._publish(
                AgentEscalationRequested(
                    session_id=session_id,
                    node_id=node.id,
                    sistema=reply["sistema"],
                    motivo=result.motivo,
                )
            )

        return ChatResponse(reply=reply, audit=audit.to_dict(), session_id=session_id)

    async def _publish(self, event: DomainEvent) -> None:
        """Publica sin dejar jamás que un consumidor tumbe el turno."""
        if self.events is None:
            return
        try:
            await self.events.publish(event)
        except Exception:  # noqa: BLE001
            logger.warning(
                "no se pudo publicar %s", type(event).__name__, exc_info=True
            )

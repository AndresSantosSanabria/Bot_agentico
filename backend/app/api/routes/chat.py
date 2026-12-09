"""Endpoint público del chat: POST /api/v1/chat (orquestador en cascada)."""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request

from app.domain.schemas import ChatRequest, ChatResponse

router = APIRouter(prefix="/chat", tags=["chat"])
logger = logging.getLogger(__name__)


@router.post("", response_model=ChatResponse)
async def chat(payload: ChatRequest, request: Request) -> ChatResponse:
    """Procesa un turno del usuario (texto, botón o bienvenida) y devuelve
    la respuesta quemada + la auditoría de la ruta ejecutada."""
    orchestrator = request.app.state.orchestrator
    try:
        return await orchestrator.handle(payload)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Fallo procesando turno del chat")
        raise HTTPException(
            status_code=503,
            detail="El asistente tuvo un inconveniente temporal. Intenta de nuevo en unos segundos.",
        ) from exc

"""Endpoint público del chat: POST /api/v1/chat (orquestador en cascada)."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException

from app.api.v1.dependencies import get_turn_service
from app.application.turn_service import TurnService
from app.domain.schemas import ChatRequest, ChatResponse

router = APIRouter(prefix="/chat", tags=["chat"])
logger = logging.getLogger(__name__)


@router.post("", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    turn_service: TurnService = Depends(get_turn_service),
) -> ChatResponse:
    """Procesa un turno del usuario (texto, botón o bienvenida) y devuelve
    la respuesta quemada + la auditoría de la ruta ejecutada."""
    try:
        return await turn_service.handle(payload)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Fallo procesando turno del chat")
        raise HTTPException(
            status_code=503,
            detail="El asistente tuvo un inconveniente temporal. Intenta de nuevo en unos segundos.",
        ) from exc

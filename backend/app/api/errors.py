"""Contrato único de errores de la API (`ErrorOut`).

Toda respuesta de error —HTTPException, validación de Pydantic o fallo
inesperado— sale con `{detail, code, request_id}`. `detail` conserva la
forma histórica (string o lista de Pydantic) para no romper a los clientes
actuales: `frontend/src/features/panel/api.js` y `frontend/src/features/chat/ChatWidget.jsx`
leen `data.detail` y ya saben interpretar ambos formatos.
"""
from __future__ import annotations

import json
import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import (
    http_exception_handler as _fastapi_http_exception_handler,
)
from fastapi.exception_handlers import (
    request_validation_exception_handler as _fastapi_validation_handler,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import request_id_var
from app.domain.schemas import ErrorOut

logger = logging.getLogger(__name__)

_CODE_BY_STATUS: dict[int, str] = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    502: "bad_gateway",
    503: "service_unavailable",
    504: "upstream_timeout",
}


def current_request_id(request: Request) -> str:
    """Request id de la petición en curso (middleware o contextvar de respaldo)."""
    from_state = getattr(request.state, "request_id", None)
    return str(from_state) if from_state else request_id_var.get()


def _json_response(status_code: int, body: dict, headers: dict | None = None) -> JSONResponse:
    """JSONResponse que descarta `content-length` heredado (el cuerpo cambia)."""
    safe_headers = {
        key: value
        for key, value in (headers or {}).items()
        if key.lower() != "content-length"
    }
    return JSONResponse(status_code=status_code, content=body, headers=safe_headers)


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Reutiliza el handler de FastAPI (forma de `detail` intacta) y añade código + request id."""
    base = await _fastapi_http_exception_handler(request, exc)
    body = json.loads(base.body) if base.body else {}
    body.setdefault("detail", "")
    body["code"] = _CODE_BY_STATUS.get(base.status_code, "error")
    body["request_id"] = current_request_id(request)
    return _json_response(base.status_code, body, dict(base.headers))


async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    """Conserva la lista `detail` de Pydantic que consume `api.js` y añade código + request id."""
    base = await _fastapi_validation_handler(request, exc)
    body = json.loads(base.body) if base.body else {}
    body["code"] = "validation_error"
    body["request_id"] = current_request_id(request)
    return _json_response(base.status_code, body, dict(base.headers))


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Última red: nunca filtra stack traces al cliente, siempre traza en logs.

    Starlette ejecuta este handler en `ServerErrorMiddleware`, que queda POR
    FUERA del middleware de contexto: se restablece el contextvar aquí para
    que la línea de log lleve el `request_id` correcto.
    """
    request_id = current_request_id(request)
    token = request_id_var.set(request_id)
    try:
        logger.exception("error no controlado | ruta=%s", request.url.path)
    finally:
        request_id_var.reset(token)
    error = ErrorOut(
        detail="Error interno del servidor. Intenta de nuevo en unos segundos.",
        code="internal_error",
        request_id=request_id,
    )
    return _json_response(500, error.model_dump())


def register_exception_handlers(app: FastAPI) -> None:
    """Instala el contrato de errores en la aplicación."""
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(HTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)

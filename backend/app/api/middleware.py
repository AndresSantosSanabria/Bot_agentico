"""Middleware ASGI: `request-id` propagado y rate limiting por IP.

- `request_id`: se genera (o se valida si viene en cabecera), se publica en
  `scope["state"]` para que `Request.state.request_id` lo vea, se inyecta en
  el contextvar que usan los logs y se devuelve en `X-Request-ID`.
- Rate limit: sólo sobre `POST /api/v1/chat`, por IP, con respuesta 429
  que respeta el contrato `ErrorOut`.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any, Awaitable, Callable, Iterable, MutableMapping

from starlette.datastructures import Headers, MutableHeaders

from app.core.logging import request_id_var

logger = logging.getLogger(__name__)

_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
RATE_LIMITED_PATHS: tuple[str, ...] = ("/api/v1/chat",)

Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]


def _resolve_request_id(scope: Scope) -> str:
    """Cabecera `X-Request-ID` si es segura; si no, uuid nuevo (anti log-injection)."""
    incoming = Headers(scope=scope).get("x-request-id")
    if incoming and _SAFE_REQUEST_ID.match(incoming):
        return incoming
    return str(uuid.uuid4())


def _client_identity(scope: Scope) -> str:
    """IP del cliente: primer salto de `X-Forwarded-For` (uvicorn con proxy-headers) o socket."""
    forwarded = Headers(scope=scope).get("x-forwarded-for")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first[:64]
    client = scope.get("client")
    if client and client[0]:
        return str(client[0])[:64]
    return "unknown"


def _get_rate_limiter(scope: Scope):
    """Limiter resuelto en tiempo de petición (se crea en `lifespan`)."""
    app = scope.get("app")
    state = getattr(app, "state", None)
    return getattr(state, "rate_limiter", None) if state is not None else None


class RequestContextMiddleware:
    """Contexto de petición: identificador trazable + cuota por IP."""

    def __init__(self, app, *, rate_limit_paths: Iterable[str] = RATE_LIMITED_PATHS) -> None:
        self.app = app
        self._paths = tuple(rate_limit_paths)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _resolve_request_id(scope)
        token = request_id_var.set(request_id)

        # `Request.state` lee de `scope["state"]`: lo publicamos ahí (esencial
        # para el handler 500, que Starlette ejecuta FUERA de este middleware).
        state = scope.get("state")
        if state is None:
            scope["state"] = {"request_id": request_id}
        elif isinstance(state, dict):
            state["request_id"] = request_id

        try:
            if await self._is_rate_limited(scope):
                await self._send_rate_limited(send, request_id)
                return

            async def send_wrapper(message: MutableMapping[str, Any]) -> None:
                if message["type"] == "http.response.start":
                    MutableHeaders(scope=message)["X-Request-ID"] = request_id
                await send(message)

            await self.app(scope, receive, send_wrapper)
        finally:
            request_id_var.reset(token)

    async def _is_rate_limited(self, scope: Scope) -> bool:
        if scope.get("method") != "POST" or scope.get("path") not in self._paths:
            return False
        limiter = _get_rate_limiter(scope)
        if limiter is None:
            return False
        return not await limiter.allow(_client_identity(scope))

    @staticmethod
    async def _send_rate_limited(send: Send, request_id: str) -> None:
        body = json.dumps(
            {
                "detail": (
                    "Demasiadas solicitudes desde tu equipo. "
                    "Espera unos segundos y vuelve a intentarlo."
                ),
                "code": "rate_limited",
                "request_id": request_id,
            },
            ensure_ascii=False,
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 429,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"x-request-id", request_id.encode("ascii")),
                    (b"retry-after", b"5"),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

"""Logging estructurado con `request_id` propagado por contextvar.

Se configura en el arranque (`lifespan`), nunca al importar módulos: una
configuración con efectos secundarios en `import` impide usar la aplicación
como librería y pisaba la configuración de uvicorn.
"""
from __future__ import annotations

import contextvars
import logging

# Identificador de la petición en curso; lo fija `RequestContextMiddleware`.
request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id", default="-"
)

LOG_FORMAT = (
    "%(asctime)s | %(levelname)-7s | %(name)s | [%(request_id)s] %(message)s"
)

APP_LOGGER_NAME = "app"


class RequestIdFilter(logging.Filter):
    """Inyecta `record.request_id` cuando el formatter lo pide y falta."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id"):
            record.request_id = request_id_var.get()
        return True


def configure_logging(debug: bool = False) -> None:
    """Idempotente: añade un único handler al árbol de loggers `app.*`.

    No toca el logger raíz para no competir con la configuración de uvicorn
    ni arrastrar los logs de terceros (openai, asyncpg, redis) al modo DEBUG.
    """
    level = logging.DEBUG if debug else logging.INFO
    logger = logging.getLogger(APP_LOGGER_NAME)
    logger.setLevel(level)

    if not any(getattr(handler, "_helpdesk_handler", False) for handler in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        handler.addFilter(RequestIdFilter())
        handler._helpdesk_handler = True  # marca de autoría para la próxima llamada
        logger.addHandler(handler)

    # Los mensajes ya salen por nuestro handler: no duplicar en root/uvicorn.
    logger.propagate = False

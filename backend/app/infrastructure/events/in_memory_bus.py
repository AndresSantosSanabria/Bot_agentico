"""Bus de eventos en memoria (un solo proceso, sin dependencias externas)."""
from __future__ import annotations

import logging
from collections import defaultdict

from app.domain.events import DomainEvent
from app.domain.ports.events import EventHandler

logger = logging.getLogger(__name__)


class InMemoryEventBus:
    """Despacha en orden de suscripción y aísla el fallo de cada handler.

    Un consumidor que falle jamás interrumpe al publicador ni a los demás
    suscriptores: la respuesta del chat no depende de la auditoría.
    """

    def __init__(self) -> None:
        self._handlers: dict[type[DomainEvent], list[EventHandler]] = defaultdict(list)

    def subscribe(self, event_type: type[DomainEvent], handler: EventHandler) -> None:
        self._handlers[event_type].append(handler)

    async def publish(self, event: DomainEvent) -> None:
        for event_type, handlers in list(self._handlers.items()):
            if not isinstance(event, event_type):
                continue
            for handler in handlers:
                try:
                    await handler(event)
                except Exception:  # noqa: BLE001 - nunca tumbar al publicador
                    logger.warning(
                        "handler %s falló al procesar %s",
                        getattr(handler, "__qualname__", repr(handler)),
                        type(event).__name__,
                        exc_info=True,
                    )

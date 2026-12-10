"""Puerto del bus de eventos de dominio (hexagonal: sólo `typing.Protocol`)."""
from __future__ import annotations

from typing import Awaitable, Callable, Protocol

from app.domain.events import DomainEvent

# Un handler recibe el evento; la variancia de tipos se resuelve en runtime
# (cada consumidor estrecha a su tipo concreto).
EventHandler = Callable[[DomainEvent], Awaitable[None]]


class EventBus(Protocol):
    """Despacha eventos a suscriptores sin romper jamás al publicador."""

    async def publish(self, event: DomainEvent) -> None: ...

    def subscribe(self, event_type: type[DomainEvent], handler: EventHandler) -> None: ...

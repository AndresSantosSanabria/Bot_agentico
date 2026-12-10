"""Errores de dominio (puros: sin dependencias de infraestructura).

`SessionConflictError` vive aquí porque describe un conflicto de concurrencia
del agregado de sesión: lo lanza el adaptador Redis (infraestructura importa
dominio) y lo captura el caso de uso `TurnService` (aplicación importa
dominio), sin invertir dependencias.
"""
from __future__ import annotations


class SessionConflictError(RuntimeError):
    """Otra escritura avanzó `version` entre la lectura y la escritura."""

    def __init__(self, session_id: str, expected: int, found: int | None) -> None:
        super().__init__(
            f"Conflicto de sesión {session_id[:8]}: versión {expected} "
            f"esperada, encontrada {found}"
        )
        self.session_id = session_id
        self.expected = expected
        self.found = found

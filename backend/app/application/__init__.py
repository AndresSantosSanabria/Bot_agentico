"""Casos de uso (capa de aplicación).

Sólo importa `app.domain` y `app.core`: la infraestructura entra
inyectada desde el composition root (`app/main.py`) a través de los
puertos (`domain/ports`).
"""
from __future__ import annotations

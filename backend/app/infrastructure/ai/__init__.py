"""Backends LLM multi-proveedor (adaptadores de infraestructura).

Sólo los compone el composition root (`app/main.py`): la capa de
aplicación recibe el backend inyectado a través del puerto `BackendFactory`.
"""
from __future__ import annotations

from app.infrastructure.ai.factory import build_backend

__all__ = ["build_backend"]

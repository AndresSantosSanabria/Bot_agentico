"""Session IDs firmados por el servidor (C1).

El cliente nunca inventa el identificador de sesión: el backend emite un
token `<uuid>.<hmac-sha256>` y sólo acepta de vuelta tokens cuya firma
valida con `JWT_SECRET`. Un `session_id` manipulado se descarta y se emite
uno nuevo, de modo que nadie puede leer ni mutar la sesión de otro usuario.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import uuid

from app.core.config import get_settings

_SEPARATOR = "."


def _signature(raw: str) -> str:
    """HMAC-SHA256 del uuid con el secreto de la aplicación (base64url sin relleno)."""
    key = get_settings().jwt_secret.encode("utf-8")
    digest = hmac.new(key, raw.encode("utf-8"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def issue_session_id() -> str:
    """Genera un session_id nuevo, firmado y no manipulable (80 caracteres)."""
    raw = str(uuid.uuid4())
    return f"{raw}{_SEPARATOR}{_signature(raw)}"


def verify_session_id(candidate: str | None) -> str | None:
    """Devuelve el token normalizado si la firma es válida; si no, None."""
    if not candidate or _SEPARATOR not in candidate:
        return None
    raw, signature = candidate.rsplit(_SEPARATOR, 1)
    try:
        uuid.UUID(raw)
    except (AttributeError, TypeError, ValueError):
        return None
    if not hmac.compare_digest(signature, _signature(raw)):
        return None
    return f"{raw}{_SEPARATOR}{signature}"

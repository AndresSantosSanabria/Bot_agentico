"""Configuración global de la aplicación con Pydantic Settings (env + .env)."""
from __future__ import annotations

import logging
import secrets
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

# Valores históricos publicados en el repositorio: en producción se consideran
# "no configurados" y bloquean el arranque (C3).
DEFAULT_JWT_SECRET = "cambiar-este-secreto-en-produccion"
DEFAULT_SEED_ADMIN_PASSWORD = "Admin123!"

_SECRET_GENERATOR_HINT = (
    "  python -c \"import secrets; print(secrets.token_urlsafe(48))\""
)


class Settings(BaseSettings):
    """Variables de entorno validadas y tipadas."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Entorno ---
    app_name: str = "Mesa de Ayuda Híbrida"
    environment: str = "production"
    debug: bool = False

    # --- Infraestructura ---
    database_url: str = "postgresql://helpdesk:helpdesk@localhost:5432/helpdesk"
    redis_url: str = "redis://localhost:6379/0"

    # --- Proveedor de IA multi (openai | anthropic | ollama) ---
    ai_provider: str = "openai"
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-3-5-haiku-latest"
    ollama_base_url: str = "http://localhost:11434/v1"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    llm_model: str = "gpt-4o-mini"
    llm_max_tokens: int = 100

    # --- Umbrales del router semántico en cascada ---
    vector_high_threshold: float = 0.85
    vector_gray_low_threshold: float = 0.72
    sistema_boost: float = 0.04

    # --- Sesión (Redis) ---
    session_ttl_seconds: int = 1800

    # --- Rate limiting por IP sobre POST /api/v1/chat (C2) ---
    chat_rate_limit: int = 60
    chat_rate_window_seconds: int = 60

    # --- Seguridad ---
    jwt_secret: str = DEFAULT_JWT_SECRET
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    # --- CORS ---
    cors_origins: str = "*"

    # --- Estáticos de React compilados ---
    static_dir: str = "frontend/dist"

    # --- Manuales .pptx consumidos por la guía IA (relativo al CWD o absoluto) ---
    manuals_dir: str = "frontend/public/manuales"
    documents_dir: str = "data/documents"

    # --- Semilla del administrador (primer arranque) ---
    seed_admin_username: str = "admin"
    seed_admin_password: str = DEFAULT_SEED_ADMIN_PASSWORD
    seed_admin_name: str = "Administrador"

    # ------------------------------------------------------------------
    # Secretos en tiempo de ejecución (C3)
    # ------------------------------------------------------------------
    def resolve_runtime_secrets(self) -> None:
        """Valida los secretos antes de servir; se llama en `lifespan`.

        - Producción: si `JWT_SECRET` o `SEED_ADMIN_PASSWORD` siguen con el
          valor por defecto (o están vacíos) el arranque **falla** con un
          mensaje accionable. Nunca se ejecuta producción con credenciales
          publicadas en el repositorio.
        - Resto de entornos: un secreto ausente se sustituye por uno efímero
          aleatorio para no arrancar con una clave conocida por todos.
        """
        is_production = self.environment.strip().lower() == "production"
        secret_is_default = not self.jwt_secret.strip() or self.jwt_secret == DEFAULT_JWT_SECRET
        seed_is_default = (
            not self.seed_admin_password.strip()
            or self.seed_admin_password == DEFAULT_SEED_ADMIN_PASSWORD
        )

        if not is_production:
            if secret_is_default:
                self.jwt_secret = secrets.token_urlsafe(48)
                logger.warning(
                    "JWT_SECRET no configurado: generado un secreto efímero. "
                    "Las sesiones JWT se invalidarán en cada reinicio."
                )
            if seed_is_default:
                logger.debug("SEED_ADMIN_PASSWORD no configurado: se usa el valor de desarrollo.")
            return

        problems: list[str] = []
        if secret_is_default:
            problems.append(
                "  - JWT_SECRET: vacío o con el valor por defecto "
                f"('{DEFAULT_JWT_SECRET}')."
            )
        if seed_is_default:
            problems.append(
                "  - SEED_ADMIN_PASSWORD: vacío o con el valor por defecto "
                f"('{DEFAULT_SEED_ADMIN_PASSWORD}')."
            )
        if not problems:
            return
        raise RuntimeError(
            "Arranque bloqueado: falta configuración de seguridad en modo "
            f"production ({self.environment}).\n"
            + "\n".join(problems)
            + "\n\nGenera un valor seguro con:\n"
            + _SECRET_GENERATOR_HINT
            + "\nY define ambas variables en tu archivo .env antes de levantar el "
            "contenedor (ver .env.example y README)."
        )

    @property
    def cors_origin_list(self) -> list[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def ai_enabled(self) -> bool:
        """True si el proveedor activo está configurado (no implica conectividad)."""
        provider = self.ai_provider.strip().lower()
        if provider == "anthropic":
            return bool(self.anthropic_api_key.strip())
        if provider == "ollama":
            return True
        return bool(self.openai_api_key.strip())

    @property
    def ai_environment_key(self) -> str:
        """Clave del entorno según el proveedor activo ('' si no aplica)."""
        provider = self.ai_provider.strip().lower()
        if provider == "anthropic":
            return self.anthropic_api_key
        if provider == "ollama":
            return ""
        return self.openai_api_key


@lru_cache
def get_settings() -> Settings:
    """Instancia única de Settings (cacheada)."""
    return Settings()

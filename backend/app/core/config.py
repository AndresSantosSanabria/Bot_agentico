"""Configuración global de la aplicación con Pydantic Settings (env + .env)."""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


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

    # --- Proveedor de IA (100% Cloud API, sin infraestructura local) ---
    openai_api_key: str = ""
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

    # --- Seguridad ---
    jwt_secret: str = "cambiar-este-secreto-en-produccion"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    # --- CORS ---
    cors_origins: str = "*"

    # --- Estáticos de React compilados ---
    static_dir: str = "frontend/dist"

    # --- Semilla del administrador (primer arranque) ---
    seed_admin_username: str = "admin"
    seed_admin_password: str = "Admin123!"
    seed_admin_name: str = "Administrador"

    @property
    def cors_origin_list(self) -> list[str]:
        if self.cors_origins.strip() == "*":
            return ["*"]
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def ai_enabled(self) -> bool:
        return bool(self.openai_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    """Instancia única de Settings (cacheada)."""
    return Settings()

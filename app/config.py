"""Configuración centralizada cargada desde variables de entorno."""

from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración del backend BFF inyectada vía entorno o archivo .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Identidad de la app
    app_name: str = "StreamApp Media BFF"
    app_version: str = "1.0.0"

    # Seerr / Jellyseerr / Overseerr
    seerr_url: str = "http://jellyseerr:5055"
    seerr_api_key: str = ""
    seerr_language: str = "es"

    # Radarr
    radarr_url: str = "http://radarr:7878"
    radarr_api_key: str = ""

    # Sonarr
    sonarr_url: str = "http://sonarr:8989"
    sonarr_api_key: str = ""

    # qBittorrent
    qbit_url: str = "http://qbittorrent:8080"
    qbit_username: str = ""
    qbit_password: str = ""
    qbit_include_orphan_seeding: bool = False

    # HTTP & Logging
    http_timeout_seconds: float = 8.0
    log_level: str = "INFO"

    # Seguridad opcional (si está vacía, acceso directo; si tiene valor, exige X-App-Token)
    app_token: str = ""

    @field_validator("seerr_url", "radarr_url", "sonarr_url", "qbit_url", mode="before")
    @classmethod
    def strip_trailing_slash(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip().rstrip("/")
        return value

    @field_validator(
        "seerr_api_key",
        "radarr_api_key",
        "sonarr_api_key",
        "qbit_username",
        "qbit_password",
        "app_token",
        mode="before",
    )
    @classmethod
    def strip_whitespace(cls, value: str) -> str:
        if isinstance(value, str):
            return value.strip()
        return value


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Devuelve la instancia singleton cacheada de configuración."""
    return Settings()

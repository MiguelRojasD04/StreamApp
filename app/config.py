"""Configuración centralizada cargada desde variables de entorno."""

from functools import lru_cache
from pathlib import Path
from typing import Optional
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _load_app_version() -> str:
    """Lee la versión actual desde el archivo VERSION en la raíz del proyecto."""
    version_file = Path(__file__).resolve().parent.parent / "VERSION"
    if version_file.exists():
        text = version_file.read_text(encoding="utf-8").strip()
        if text:
            return text
    return "1.3.0"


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
    app_version: str = _load_app_version()

    # Seerr / Jellyseerr / Overseerr
    seerr_url: str = "http://jellyseerr:5055"
    seerr_api_key: str = ""
    seerr_language: str = "es"

    # Radarr
    radarr_url: str = "http://radarr:7878"
    radarr_api_key: str = ""
    radarr_hd_profile_id: Optional[int] = None
    radarr_4k_profile_id: Optional[int] = None

    # Sonarr
    sonarr_url: str = "http://sonarr:8989"
    sonarr_api_key: str = ""
    sonarr_hd_profile_id: Optional[int] = None
    sonarr_4k_profile_id: Optional[int] = None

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

    @field_validator(
        "radarr_hd_profile_id",
        "radarr_4k_profile_id",
        "sonarr_hd_profile_id",
        "sonarr_4k_profile_id",
        mode="before",
    )
    @classmethod
    def empty_str_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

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

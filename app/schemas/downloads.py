"""Schemas Pydantic para el monitor de descargas y cancelación/borrado."""

from typing import Literal, Optional
from pydantic import BaseModel, Field

DownloadSource = Literal["radarr", "sonarr", "qbittorrent"]
DownloadMediaType = Literal["movie", "tv", "other"]
DownloadState = Literal[
    "downloading",
    "importing",
    "paused",
    "queued",
    "stalled",
    "seeding",
    "warning",
    "error",
    "unknown",
]


class DownloadItem(BaseModel):
    """Descarga unificada tras cruzar Radarr/Sonarr con qBittorrent."""

    id: str
    source: DownloadSource
    media_type: DownloadMediaType
    title: str
    subtitle: Optional[str] = None
    release_name: Optional[str] = None
    torrent_hash: Optional[str] = None
    state: DownloadState = "unknown"
    state_label: str = "Desconocido"
    quality: str = "Desconocida"
    languages: list[str] = Field(default_factory=list)
    progress: float = Field(default=0.0, ge=0.0, le=100.0)
    download_speed_bps: int = 0
    download_speed_human: str = "0 B/s"
    downloaded_bytes: int = 0
    total_bytes: int = 0
    size_human: str = "0 B / 0 B"
    eta_seconds: Optional[int] = None
    eta_human: str = "—"
    has_alert: bool = False
    alert_level: Optional[Literal["warning", "error"]] = None
    alert_messages: list[str] = Field(default_factory=list)
    can_blocklist: bool = False
    can_force_import: bool = False
    episode_count: int = 1
    series_id: Optional[int] = None
    series_title: Optional[str] = None
    season_number: Optional[int] = None
    episode_number: Optional[int] = None
    episode_code: Optional[str] = None


class ServiceStatusNote(BaseModel):
    """Estado individual de cada fuente consultada durante la agregación."""

    service: DownloadSource
    ok: bool
    configured: bool = True
    error: Optional[str] = None


class DownloadsSummary(BaseModel):
    """Métricas agregadas para la cabecera y el badge de la Tab Bar."""

    active_count: int = 0
    total_count: int = 0
    total_speed_bps: int = 0
    total_speed_human: str = "0 B/s"
    warnings_count: int = 0


class DownloadsResponse(BaseModel):
    """Respuesta completa del monitor de descargas en tiempo real."""

    items: list[DownloadItem] = Field(default_factory=list)
    summary: DownloadsSummary = Field(default_factory=DownloadsSummary)
    services: list[ServiceStatusNote] = Field(default_factory=list)
    updated_at: str


class DeleteDownloadResponse(BaseModel):
    """Resultado de cancelar/borrar una descarga desde Radarr, Sonarr o qBittorrent."""

    success: bool = True
    source: DownloadSource
    id: str
    remove_from_client: bool = True
    blocklist: bool = False
    delete_media: bool = False
    removed_torrents: int = 0
    message: str


class ForceImportResponse(BaseModel):
    """Resultado tras forzar la importación manual de una descarga en Radarr o Sonarr."""

    success: bool = True
    source: DownloadSource
    id: str
    imported_files: int = 0
    command_id: Optional[int] = None
    message: str

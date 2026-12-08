"""Modelos Pydantic de respuesta y entrada del BFF."""

from app.schemas.downloads import (
    DeleteDownloadResponse,
    DownloadItem,
    DownloadMediaType,
    DownloadSource,
    DownloadsResponse,
    DownloadsSummary,
    DownloadState,
    ServiceStatusNote,
)
from app.schemas.health import HealthResponse, ServiceHealth
from app.schemas.media import (
    MediaAvailability,
    MediaDetailResponse,
    MediaRequestPayload,
    MediaRequestResponse,
    MediaSearchItem,
    MediaType,
    SearchResponse,
    SeasonInfo,
)

__all__ = [
    "DeleteDownloadResponse",
    "DownloadItem",
    "DownloadMediaType",
    "DownloadSource",
    "DownloadsResponse",
    "DownloadsSummary",
    "DownloadState",
    "HealthResponse",
    "MediaAvailability",
    "MediaDetailResponse",
    "MediaRequestPayload",
    "MediaRequestResponse",
    "MediaSearchItem",
    "MediaType",
    "SearchResponse",
    "SeasonInfo",
    "ServiceHealth",
    "ServiceStatusNote",
]

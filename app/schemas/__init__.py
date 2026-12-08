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
    DeleteMediaResponse,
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
    "DeleteMediaResponse",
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

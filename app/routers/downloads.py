"""Endpoints REST del monitor de descargas y cancelación/borrado."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.clients.base import (
    ServiceAuthError,
    ServiceClientError,
    ServiceNotConfiguredError,
    ServiceNotFoundError,
    ServiceUnavailableError,
)
from app.schemas.downloads import (
    DeleteDownloadResponse,
    DownloadSource,
    DownloadsResponse,
    ForceImportResponse,
)
from app.security import verify_app_token
from app.services.downloads_service import DownloadsService

router = APIRouter(prefix="/api", tags=["downloads"], dependencies=[Depends(verify_app_token)])


def _get_downloads_service(request: Request) -> DownloadsService:
    return request.app.state.downloads_service


@router.get("/downloads", response_model=DownloadsResponse)
async def list_downloads(
    request: Request,
    include_seeding: Optional[bool] = Query(
        default=None,
        description="Incluir torrents huérfanos en estado completado/seeding de qBittorrent",
    ),
) -> DownloadsResponse:
    """Devuelve las descargas activas cruzando Radarr, Sonarr y qBittorrent."""
    service = _get_downloads_service(request)
    return await service.get_downloads(include_seeding=include_seeding)


def _raise_download_error(exc: Exception) -> None:
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if isinstance(exc, ServiceNotConfiguredError):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.message) from exc
    if isinstance(exc, ServiceAuthError):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=exc.message) from exc
    if isinstance(exc, ServiceNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=exc.message) from exc
    if isinstance(exc, ServiceUnavailableError):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.message) from exc
    if isinstance(exc, ServiceClientError):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=exc.message) from exc
    raise exc


@router.post("/downloads/{source}/{item_id}/import", response_model=ForceImportResponse)
async def force_import_download(
    request: Request,
    source: DownloadSource,
    item_id: str,
) -> ForceImportResponse:
    """Fuerza la importación manual de una descarga atascada en Radarr o Sonarr."""
    service = _get_downloads_service(request)
    try:
        return await service.force_import(source=source, item_id=item_id)
    except Exception as exc:  # noqa: BLE001
        _raise_download_error(exc)


@router.delete("/downloads/{source}/{item_id}", response_model=DeleteDownloadResponse)
async def delete_download(
    request: Request,
    source: DownloadSource,
    item_id: str,
    removeFromClient: Optional[bool] = Query(
        default=None,
        description="Eliminar también el torrent y sus archivos en qBittorrent",
    ),
    remove_from_client: Optional[bool] = Query(
        default=None,
        description="Alias snake_case de removeFromClient",
    ),
    blocklist: bool = Query(
        default=False,
        description="Añadir el release a la blocklist de Radarr/Sonarr",
    ),
    deleteMedia: Optional[bool] = Query(
        default=None,
        description="Eliminar también la película/serie completa de Radarr/Sonarr, disco y Seerr",
    ),
    delete_media: Optional[bool] = Query(
        default=None,
        description="Alias snake_case de deleteMedia",
    ),
) -> DeleteDownloadResponse:
    """Cancela y elimina una descarga en Radarr, Sonarr o qBittorrent."""
    effective_remove = (
        removeFromClient
        if removeFromClient is not None
        else (remove_from_client if remove_from_client is not None else True)
    )
    effective_delete_media = (
        deleteMedia
        if deleteMedia is not None
        else (delete_media if delete_media is not None else False)
    )
    service = _get_downloads_service(request)
    try:
        return await service.delete_download(
            source=source,
            item_id=item_id,
            remove_from_client=effective_remove,
            blocklist=blocklist,
            delete_media=effective_delete_media,
        )
    except Exception as exc:  # noqa: BLE001
        _raise_download_error(exc)

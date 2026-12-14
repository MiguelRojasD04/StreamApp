"""Endpoints REST de búsqueda, detalle y solicitud de contenido (Seerr)."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.clients.base import (
    ServiceAuthError,
    ServiceClientError,
    ServiceConflictError,
    ServiceNotConfiguredError,
    ServiceNotFoundError,
    ServiceUnavailableError,
)
from app.schemas.media import (
    CancelRequestResponse,
    DeleteMediaResponse,
    ForceMediaImportResponse,
    MediaDetailResponse,
    MediaRequestPayload,
    MediaRequestResponse,
    MediaType,
    RequestsResponse,
    SearchResponse,
    TriggerSearchResponse,
)
from app.security import verify_app_token
from app.services.media_service import MediaService

router = APIRouter(prefix="/api", tags=["media"], dependencies=[Depends(verify_app_token)])


def _get_media_service(request: Request) -> MediaService:
    return request.app.state.media_service


def _raise_http_error(exc: Exception) -> None:
    if isinstance(exc, ValueError):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    if isinstance(exc, ServiceNotConfiguredError):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.message) from exc
    if isinstance(exc, ServiceAuthError):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=exc.message) from exc
    if isinstance(exc, ServiceNotFoundError):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=exc.message) from exc
    if isinstance(exc, ServiceConflictError):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=exc.message) from exc
    if isinstance(exc, ServiceUnavailableError):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.message) from exc
    if isinstance(exc, ServiceClientError):
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=exc.message) from exc
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Error interno al consultar Seerr.",
    ) from exc


@router.get("/search", response_model=SearchResponse)
async def search_media(
    request: Request,
    query: str = Query(..., min_length=1, max_length=120, description="Texto a buscar en Seerr"),
    page: int = Query(1, ge=1, le=50),
) -> SearchResponse:
    """Busca películas y series en tiempo real vía Seerr."""
    cleaned = query.strip()
    if not cleaned:
        return SearchResponse(query="", page=1, total_pages=1, total_results=0, results=[])
    service = _get_media_service(request)
    try:
        return await service.search(query=cleaned, page=page)
    except Exception as exc:  # noqa: BLE001
        _raise_http_error(exc)


@router.get("/discover", response_model=SearchResponse)
async def discover_trending(
    request: Request,
    page: int = Query(1, ge=1, le=20),
) -> SearchResponse:
    """Obtiene títulos en tendencia de Seerr para la pantalla inicial de Explorar."""
    service = _get_media_service(request)
    try:
        return await service.discover_trending(page=page)
    except Exception as exc:  # noqa: BLE001
        _raise_http_error(exc)


@router.get("/media/{media_type}/{media_id}", response_model=MediaDetailResponse)
async def get_media_detail(
    request: Request,
    media_type: MediaType,
    media_id: int,
) -> MediaDetailResponse:
    """Obtiene sinopsis, metadatos y selector de temporadas para una película o serie."""
    if media_id <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="ID multimedia inválido.")
    service = _get_media_service(request)
    try:
        return await service.get_detail(media_type=media_type, tmdb_id=media_id)
    except Exception as exc:  # noqa: BLE001
        _raise_http_error(exc)


@router.post("/request", response_model=MediaRequestResponse, status_code=status.HTTP_201_CREATED)
async def request_media(
    request: Request,
    payload: MediaRequestPayload,
) -> MediaRequestResponse:
    """Solicita una película o las temporadas seleccionadas de una serie en Seerr."""
    service = _get_media_service(request)
    try:
        return await service.create_request(payload)
    except Exception as exc:  # noqa: BLE001
        _raise_http_error(exc)


@router.post("/media/{media_type}/{media_id}/search", response_model=TriggerSearchResponse)
async def trigger_media_search(
    request: Request,
    media_type: MediaType,
    media_id: int,
) -> TriggerSearchResponse:
    """Lanza una búsqueda manual inmediata en Radarr o Sonarr para un título pendiente/faltante."""
    if media_id <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="ID multimedia inválido.")
    service = _get_media_service(request)
    try:
        return await service.trigger_arr_search(media_type=media_type, tmdb_id=media_id)
    except Exception as exc:  # noqa: BLE001
        _raise_http_error(exc)


@router.post("/media/{media_type}/{media_id}/import", response_model=ForceMediaImportResponse)
async def force_media_import(
    request: Request,
    media_type: MediaType,
    media_id: int,
) -> ForceMediaImportResponse:
    """Fuerza la importación manual en Radarr o Sonarr cuando la descarga ya está al 100 % y atascada."""
    if media_id <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="ID multimedia inválido.")
    service = _get_media_service(request)
    try:
        return await service.force_arr_import(media_type=media_type, tmdb_id=media_id)
    except Exception as exc:  # noqa: BLE001
        _raise_http_error(exc)


@router.delete("/media/{media_type}/{media_id}", response_model=DeleteMediaResponse)
async def delete_media(
    request: Request,
    media_type: MediaType,
    media_id: int,
    deleteFiles: bool = Query(
        default=True,
        description="Borrar también los archivos del disco en Radarr/Sonarr",
    ),
) -> DeleteMediaResponse:
    """Elimina por completo una película o serie de Radarr/Sonarr (disco), qBittorrent y Seerr."""
    if media_id <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="ID multimedia inválido.")
    service = _get_media_service(request)
    try:
        return await service.delete_media_completely(
            media_type=media_type,
            tmdb_id=media_id,
            delete_files=deleteFiles,
        )
    except Exception as exc:  # noqa: BLE001
        _raise_http_error(exc)


@router.get("/requests", response_model=RequestsResponse)
async def list_requests(
    request: Request,
    take: int = Query(50, ge=1, le=100, description="Número máximo de solicitudes a devolver"),
    skip: int = Query(0, ge=0, description="Desplazamiento para paginación"),
) -> RequestsResponse:
    """Lista las películas y series solicitadas en Seerr junto a su estado actual."""
    service = _get_media_service(request)
    try:
        return await service.list_requests(take=take, skip=skip)
    except Exception as exc:  # noqa: BLE001
        _raise_http_error(exc)


@router.delete("/requests/{request_id}", response_model=CancelRequestResponse)
async def cancel_request(
    request: Request,
    request_id: int,
) -> CancelRequestResponse:
    """Cancela o elimina una solicitud concreta en Seerr."""
    if request_id <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="ID de solicitud inválido.")
    service = _get_media_service(request)
    try:
        return await service.cancel_request(request_id)
    except Exception as exc:  # noqa: BLE001
        _raise_http_error(exc)

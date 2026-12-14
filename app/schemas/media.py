"""Schemas Pydantic para búsqueda, detalle y solicitudes de contenido vía Seerr."""

from typing import Literal, Optional, Union
from pydantic import BaseModel, Field

MediaType = Literal["movie", "tv"]
QualityTier = Literal["hd", "4k"]
MediaAvailability = Literal[
    "available",
    "partially_available",
    "processing",
    "pending",
    "unavailable",
]
DiagnosticStage = Literal[
    "unreleased",
    "downloading",
    "stalled",
    "import_blocked",
    "missing_release",
    "unmonitored",
    "pending_approval",
    "waiting_sync",
    "not_in_arr",
    "complete",
]


class MediaDiagnostic(BaseModel):
    """Explica con exactitud por qué un título está en Procesando/Pendiente y qué falta."""

    stage: DiagnosticStage
    headline: str
    detail: str
    missing_episodes: list[str] = Field(default_factory=list)
    missing_episodes_total: int = 0
    downloaded_episodes_count: int = 0
    aired_episodes_count: int = 0
    upcoming_episodes_count: int = 0
    next_air_date: Optional[str] = None
    active_queue_count: int = 0
    queue_warnings: list[str] = Field(default_factory=list)
    can_trigger_search: bool = False
    can_force_import: bool = False


class MediaSearchItem(BaseModel):
    """Tarjeta normalizada de película o serie devuelta por Seerr."""

    id: int
    media_type: MediaType
    title: str
    original_title: Optional[str] = None
    year: Optional[str] = None
    overview: str = ""
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    rating: Optional[float] = None
    availability: MediaAvailability = "unavailable"
    availability_label: str = "No disponible"
    media_status_code: Optional[int] = None


class SearchResponse(BaseModel):
    """Respuesta unificada de búsqueda o exploración."""

    query: str = ""
    page: int = 1
    total_pages: int = 1
    total_results: int = 0
    results: list[MediaSearchItem] = Field(default_factory=list)


class SeasonInfo(BaseModel):
    """Estado e información de una temporada individual de una serie."""

    season_number: int
    name: str
    episode_count: int = 0
    air_date: Optional[str] = None
    poster_url: Optional[str] = None
    availability: MediaAvailability = "unavailable"
    availability_label: str = "No disponible"
    requestable: bool = True


class MediaDetailResponse(BaseModel):
    """Vista de detalle de película o serie con temporadas y estado real."""

    id: int
    media_type: MediaType
    title: str
    original_title: Optional[str] = None
    tagline: Optional[str] = None
    year: Optional[str] = None
    overview: str = ""
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    rating: Optional[float] = None
    runtime: Optional[int] = None
    genres: list[str] = Field(default_factory=list)
    status: Optional[str] = None
    availability: MediaAvailability = "unavailable"
    availability_label: str = "No disponible"
    number_of_seasons: Optional[int] = None
    number_of_episodes: Optional[int] = None
    seasons: list[SeasonInfo] = Field(default_factory=list)
    requestable: bool = True
    diagnostic: Optional[MediaDiagnostic] = None


class MediaRequestPayload(BaseModel):
    """Payload enviado por el frontend para solicitar película o temporadas de serie."""

    media_type: MediaType
    media_id: int = Field(..., gt=0)
    seasons: Optional[Union[list[int], Literal["all"]]] = None
    is_4k: bool = False
    quality: Optional[QualityTier] = None


class MediaRequestResponse(BaseModel):
    """Confirmación tras enviar una solicitud a Seerr."""

    success: bool = True
    request_id: Optional[int] = None
    media_type: MediaType
    media_id: int
    status: str = "pending"
    quality: QualityTier = "hd"
    profile_name: Optional[str] = None
    message: str


class DeleteMediaResponse(BaseModel):
    """Resultado tras eliminar por completo una película o serie del servidor."""

    success: bool = True
    media_type: MediaType
    media_id: int
    deleted_from_arr: bool = False
    deleted_from_seerr: bool = False
    removed_queue_items: int = 0
    removed_torrents: int = 0
    message: str


class TriggerSearchResponse(BaseModel):
    """Confirmación tras lanzar una búsqueda manual en Radarr o Sonarr."""

    success: bool = True
    service: str
    message: str


class ForceMediaImportResponse(BaseModel):
    """Confirmación tras forzar la importación manual desde el detalle del título."""

    success: bool = True
    service: str
    imported_files: int = 0
    command_id: Optional[int] = None
    message: str


RequestState = Literal["pending", "approved", "declined", "failed"]


class UserRequestItem(BaseModel):
    """Solicitud de película o serie realizada en Seerr con estado y metadatos enriquecidos."""

    request_id: int
    media_id: int
    media_type: MediaType
    title: str
    year: Optional[str] = None
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    rating: Optional[float] = None
    availability: MediaAvailability = "pending"
    availability_label: str = "Pendiente"
    request_status: RequestState = "pending"
    request_status_label: str = "Pendiente"
    requested_seasons: list[int] = Field(default_factory=list)
    requested_by: Optional[str] = None
    created_at: Optional[str] = None
    is_4k: bool = False
    quality_label: Optional[str] = None
    status_stage: Optional[DiagnosticStage] = None
    status_reason: Optional[str] = None


class RequestsSummary(BaseModel):
    """Contadores rápidos para la vista de Solicitudes."""

    total_count: int = 0
    in_progress_count: int = 0
    available_count: int = 0
    declined_count: int = 0


class RequestsResponse(BaseModel):
    """Listado unificado de solicitudes en Seerr."""

    items: list[UserRequestItem] = Field(default_factory=list)
    summary: RequestsSummary = Field(default_factory=RequestsSummary)


class CancelRequestResponse(BaseModel):
    """Confirmación tras cancelar una solicitud concreta en Seerr."""

    success: bool = True
    request_id: int
    message: str

"""Servicio de búsqueda, detalle y solicitud de contenido vía Seerr."""

from typing import Any, Optional

from app.clients.seerr_client import SeerrClient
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

TMDB_POSTER_BASE = "https://image.tmdb.org/t/p/w342"
TMDB_BACKDROP_BASE = "https://image.tmdb.org/t/p/w780"

STATUS_MAP: dict[int, tuple[MediaAvailability, str]] = {
    5: ("available", "Disponible"),
    4: ("partially_available", "Parcial"),
    3: ("processing", "Procesando"),
    2: ("pending", "Pendiente"),
    1: ("unavailable", "No disponible"),
}

AVAILABILITY_RANK: dict[MediaAvailability, int] = {
    "unavailable": 0,
    "pending": 1,
    "processing": 2,
    "partially_available": 3,
    "available": 4,
}


def _build_image_url(base: str, path: Optional[str]) -> Optional[str]:
    if not path or not isinstance(path, str):
        return None
    if path.startswith("http://") or path.startswith("https://"):
        return path
    return f"{base}{path}"


def _extract_year(date_str: Optional[str]) -> Optional[str]:
    if not date_str or not isinstance(date_str, str):
        return None
    cleaned = date_str.strip()
    return cleaned[:4] if len(cleaned) >= 4 and cleaned[:4].isdigit() else None


def _map_status(status_code: Optional[int]) -> tuple[MediaAvailability, str]:
    if status_code is None:
        return ("unavailable", "No disponible")
    return STATUS_MAP.get(status_code, ("unavailable", "No disponible"))


def _round_rating(value: Any) -> Optional[float]:
    if isinstance(value, (int, float)) and value > 0:
        return round(float(value), 1)
    return None


class MediaService:
    """Normaliza las respuestas de Seerr para la interfaz móvil PWA."""

    def __init__(self, seerr_client: SeerrClient) -> None:
        self.seerr = seerr_client

    def _normalize_search_item(self, raw: dict[str, Any]) -> Optional[MediaSearchItem]:
        media_type = raw.get("mediaType")
        if media_type not in ("movie", "tv"):
            return None

        media_info = raw.get("mediaInfo") or {}
        status_code = media_info.get("status")
        availability, label = _map_status(status_code)

        if media_type == "movie":
            title = raw.get("title") or raw.get("originalTitle") or "Sin título"
            original_title = raw.get("originalTitle")
            year = _extract_year(raw.get("releaseDate"))
        else:
            title = raw.get("name") or raw.get("originalName") or "Sin título"
            original_title = raw.get("originalName")
            year = _extract_year(raw.get("firstAirDate"))

        return MediaSearchItem(
            id=int(raw["id"]),
            media_type=media_type,
            title=title,
            original_title=original_title,
            year=year,
            overview=(raw.get("overview") or "").strip(),
            poster_url=_build_image_url(TMDB_POSTER_BASE, raw.get("posterPath")),
            backdrop_url=_build_image_url(TMDB_BACKDROP_BASE, raw.get("backdropPath")),
            rating=_round_rating(raw.get("voteAverage")),
            availability=availability,
            availability_label=label,
            media_status_code=status_code if isinstance(status_code, int) else None,
        )

    async def search(self, query: str, page: int = 1) -> SearchResponse:
        raw = await self.seerr.search(query=query, page=page)
        items = [
            item
            for entry in raw.get("results", [])
            if isinstance(entry, dict)
            for item in [self._normalize_search_item(entry)]
            if item is not None
        ]
        return SearchResponse(
            query=query,
            page=int(raw.get("page") or page),
            total_pages=int(raw.get("totalPages") or 1),
            total_results=int(raw.get("totalResults") or len(items)),
            results=items,
        )

    async def discover_trending(self, page: int = 1) -> SearchResponse:
        raw = await self.seerr.discover_trending(page=page)
        items = [
            item
            for entry in raw.get("results", [])
            if isinstance(entry, dict)
            for item in [self._normalize_search_item(entry)]
            if item is not None
        ]
        return SearchResponse(
            query="",
            page=int(raw.get("page") or page),
            total_pages=int(raw.get("totalPages") or 1),
            total_results=int(raw.get("totalResults") or len(items)),
            results=items,
        )

    def _build_tv_seasons(self, raw: dict[str, Any]) -> list[SeasonInfo]:
        media_info = raw.get("mediaInfo") or {}
        season_status_by_num: dict[int, tuple[MediaAvailability, str]] = {}

        # 1. Estados reportados directamente en mediaInfo.seasons
        for s_info in media_info.get("seasons") or []:
            if not isinstance(s_info, dict):
                continue
            s_num = s_info.get("seasonNumber")
            if isinstance(s_num, int):
                season_status_by_num[s_num] = _map_status(s_info.get("status"))

        # 2. Cruzar con solicitudes activas (pendientes o aprobadas)
        for req in media_info.get("requests") or []:
            if not isinstance(req, dict):
                continue
            req_status = req.get("status")
            # En Seerr: 1 = pending, 2 = approved, 3 = declined
            if req_status not in (1, 2):
                continue
            fallback_avail: MediaAvailability = (
                "pending" if req_status == 1 else "processing"
            )
            fallback_label = "Pendiente" if req_status == 1 else "Procesando"

            for req_season in req.get("seasons") or []:
                if not isinstance(req_season, dict):
                    continue
                s_num = req_season.get("seasonNumber")
                if not isinstance(s_num, int):
                    continue
                current = season_status_by_num.get(s_num, ("unavailable", "No disponible"))
                if AVAILABILITY_RANK[fallback_avail] > AVAILABILITY_RANK[current[0]]:
                    season_status_by_num[s_num] = (fallback_avail, fallback_label)

        seasons: list[SeasonInfo] = []
        for raw_season in raw.get("seasons") or []:
            if not isinstance(raw_season, dict):
                continue
            s_num = raw_season.get("seasonNumber")
            if not isinstance(s_num, int) or s_num <= 0:
                # Omitir temporada 0 (Especiales) para evitar solicitudes erróneas
                continue

            availability, label = season_status_by_num.get(
                s_num, ("unavailable", "No disponible")
            )
            requestable = availability in ("unavailable", "partially_available")
            seasons.append(
                SeasonInfo(
                    season_number=s_num,
                    name=raw_season.get("name") or f"Temporada {s_num}",
                    episode_count=int(raw_season.get("episodeCount") or 0),
                    air_date=raw_season.get("airDate"),
                    poster_url=_build_image_url(
                        TMDB_POSTER_BASE, raw_season.get("posterPath")
                    ),
                    availability=availability,
                    availability_label=label,
                    requestable=requestable,
                )
            )

        seasons.sort(key=lambda s: s.season_number)
        return seasons

    async def get_detail(self, media_type: MediaType, tmdb_id: int) -> MediaDetailResponse:
        if media_type == "movie":
            raw = await self.seerr.get_movie(tmdb_id)
            title = raw.get("title") or raw.get("originalTitle") or "Sin título"
            original_title = raw.get("originalTitle")
            year = _extract_year(raw.get("releaseDate"))
            runtime = raw.get("runtime") if isinstance(raw.get("runtime"), int) else None
            seasons: list[SeasonInfo] = []
            num_seasons = None
            num_episodes = None
        else:
            raw = await self.seerr.get_tv(tmdb_id)
            title = raw.get("name") or raw.get("originalName") or "Sin título"
            original_title = raw.get("originalName")
            year = _extract_year(raw.get("firstAirDate"))
            ep_runtimes = raw.get("episodeRunTime") or []
            runtime = (
                int(ep_runtimes[0])
                if isinstance(ep_runtimes, list) and ep_runtimes and isinstance(ep_runtimes[0], int)
                else None
            )
            seasons = self._build_tv_seasons(raw)
            num_seasons = raw.get("numberOfSeasons") or len(seasons)
            num_episodes = raw.get("numberOfEpisodes")

        media_info = raw.get("mediaInfo") or {}
        availability, label = _map_status(media_info.get("status"))
        genres = [
            g["name"]
            for g in (raw.get("genres") or [])
            if isinstance(g, dict) and g.get("name")
        ]

        if media_type == "movie":
            requestable = availability == "unavailable"
        else:
            requestable = any(s.requestable for s in seasons) if seasons else availability == "unavailable"

        return MediaDetailResponse(
            id=int(raw.get("id") or tmdb_id),
            media_type=media_type,
            title=title,
            original_title=original_title,
            tagline=(raw.get("tagline") or "").strip() or None,
            year=year,
            overview=(raw.get("overview") or "").strip(),
            poster_url=_build_image_url(TMDB_POSTER_BASE, raw.get("posterPath")),
            backdrop_url=_build_image_url(TMDB_BACKDROP_BASE, raw.get("backdropPath")),
            rating=_round_rating(raw.get("voteAverage")),
            runtime=runtime,
            genres=genres,
            status=raw.get("status"),
            availability=availability,
            availability_label=label,
            number_of_seasons=num_seasons,
            number_of_episodes=num_episodes,
            seasons=seasons,
            requestable=requestable,
        )

    async def create_request(self, payload: MediaRequestPayload) -> MediaRequestResponse:
        seasons_arg = payload.seasons
        if payload.media_type == "tv" and isinstance(seasons_arg, list) and len(seasons_arg) == 0:
            raise ValueError("Debes seleccionar al menos una temporada para solicitar la serie.")

        result = await self.seerr.create_request(
            media_type=payload.media_type,
            media_id=payload.media_id,
            seasons=seasons_arg,
            is_4k=payload.is_4k,
        )
        request_id = result.get("id") if isinstance(result, dict) else None
        status_code = result.get("status") if isinstance(result, dict) else None
        status_text = "approved" if status_code == 2 else "pending"

        kind_label = "Película" if payload.media_type == "movie" else "Serie"
        return MediaRequestResponse(
            success=True,
            request_id=request_id if isinstance(request_id, int) else None,
            media_type=payload.media_type,
            media_id=payload.media_id,
            status=status_text,
            message=f"{kind_label} solicitada correctamente en Seerr.",
        )

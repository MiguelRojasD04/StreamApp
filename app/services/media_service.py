"""Servicio de búsqueda, detalle y solicitud de contenido vía Seerr."""

import asyncio
from typing import Any, Optional

from app.clients.arr_client import ArrClient
from app.clients.base import ServiceClientError, ServiceNotFoundError
from app.clients.qbittorrent_client import QBittorrentClient
from app.clients.seerr_client import SeerrClient
from app.schemas.media import (
    CancelRequestResponse,
    DeleteMediaResponse,
    MediaAvailability,
    MediaDetailResponse,
    MediaRequestPayload,
    MediaRequestResponse,
    MediaSearchItem,
    MediaType,
    RequestState,
    RequestsResponse,
    RequestsSummary,
    SearchResponse,
    SeasonInfo,
    UserRequestItem,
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

REQUEST_STATUS_MAP: dict[int, tuple[RequestState, str]] = {
    1: ("pending", "Pendiente"),
    2: ("approved", "Aprobada"),
    3: ("declined", "Rechazada"),
    4: ("failed", "Error"),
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
    """Normaliza las respuestas de Seerr y coordina borrados completos en el stack."""

    def __init__(
        self,
        seerr_client: SeerrClient,
        radarr_client: Optional[ArrClient] = None,
        sonarr_client: Optional[ArrClient] = None,
        qbit_client: Optional[QBittorrentClient] = None,
    ) -> None:
        self.seerr = seerr_client
        self.radarr = radarr_client
        self.sonarr = sonarr_client
        self.qbit = qbit_client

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

    async def delete_media_completely(
        self,
        *,
        media_type: MediaType,
        tmdb_id: int,
        delete_files: bool = True,
    ) -> DeleteMediaResponse:
        """Elimina película/serie por completo de Radarr/Sonarr (archivos en disco), qBittorrent y Seerr."""
        raw: dict[str, Any] = {}
        try:
            raw = (
                await self.seerr.get_movie(tmdb_id)
                if media_type == "movie"
                else await self.seerr.get_tv(tmdb_id)
            )
        except ServiceClientError:
            raw = {}

        media_info = raw.get("mediaInfo") or {}
        seerr_media_id = media_info.get("id")
        external_service_id = media_info.get("externalServiceId")
        external_ids = raw.get("externalIds") or {}
        tvdb_id = media_info.get("tvdbId") or external_ids.get("tvdbId")

        deleted_from_arr = False
        deleted_from_seerr = False
        removed_queue_items = 0
        actions: list[str] = []

        # 1. Eliminar descargas activas + biblioteca y archivos en disco en Radarr/Sonarr
        arr_client = self.radarr if media_type == "movie" else self.sonarr
        arr_label = "Radarr" if media_type == "movie" else "Sonarr"

        if arr_client and arr_client.is_configured:
            arr_id: Optional[int] = (
                int(external_service_id) if isinstance(external_service_id, int) and external_service_id > 0 else None
            )
            if arr_id is None:
                found = (
                    await arr_client.find_movie_by_tmdb(tmdb_id)
                    if media_type == "movie"
                    else await arr_client.find_series(
                        tvdb_id=int(tvdb_id) if isinstance(tvdb_id, int) else None,
                        tmdb_id=tmdb_id,
                    )
                )
                if found and isinstance(found.get("id"), int):
                    arr_id = int(found["id"])

            if arr_id is not None:
                # 1a. Cancelar cualquier descarga activa en cola + qBittorrent para este título
                try:
                    queue = await arr_client.get_queue()
                    match_key = "movieId" if media_type == "movie" else "seriesId"
                    matching = [rec for rec in queue if rec.get(match_key) == arr_id and rec.get("id") is not None]
                    if matching:
                        q_ids = [int(rec["id"]) for rec in matching]
                        hashes = sorted(
                            {
                                str(rec.get("downloadId") or "").strip().lower()
                                for rec in matching
                                if rec.get("downloadId")
                            }
                        )
                        await arr_client.delete_queue_items(
                            q_ids,
                            remove_from_client=True,
                            blocklist=False,
                        )
                        removed_queue_items = len(q_ids)
                        if hashes and self.qbit and self.qbit.is_configured:
                            try:
                                await self.qbit.delete_torrents("|".join(hashes), delete_files=True)
                            except ServiceClientError:
                                pass
                except ServiceClientError:
                    pass

                # 1b. Eliminar película/serie de Radarr/Sonarr borrando archivos del disco
                try:
                    if media_type == "movie":
                        await arr_client.delete_movie(arr_id, delete_files=delete_files)
                    else:
                        await arr_client.delete_series(arr_id, delete_files=delete_files)
                    deleted_from_arr = True
                    actions.append(
                        f"borrada de {arr_label} y disco" if delete_files else f"borrada de {arr_label}"
                    )
                except ServiceNotFoundError:
                    pass

        # 2. Limpiar solicitudes y registro de media en Seerr
        if self.seerr.is_configured:
            for req in media_info.get("requests") or []:
                if isinstance(req, dict) and isinstance(req.get("id"), int):
                    try:
                        await self.seerr.delete_request(int(req["id"]))
                    except ServiceClientError:
                        pass

            if isinstance(seerr_media_id, int) and seerr_media_id > 0:
                try:
                    await self.seerr.delete_media(seerr_media_id)
                    deleted_from_seerr = True
                    actions.append("limpiada en Seerr")
                except ServiceNotFoundError:
                    pass

        if removed_queue_items > 0:
            actions.append("descarga activa eliminada en qBittorrent")

        kind_label = "Película" if media_type == "movie" else "Serie"
        if not deleted_from_arr and not deleted_from_seerr and removed_queue_items == 0:
            message = f"{kind_label} no encontrada en {arr_label} ni en Seerr (ya estaba eliminada)."
        else:
            message = f"{kind_label} eliminada por completo ({', '.join(actions)})."

        return DeleteMediaResponse(
            success=True,
            media_type=media_type,
            media_id=tmdb_id,
            deleted_from_arr=deleted_from_arr,
            deleted_from_seerr=deleted_from_seerr,
            removed_queue_items=removed_queue_items,
            message=message,
        )

    async def list_requests(self, *, take: int = 50, skip: int = 0) -> RequestsResponse:
        """Lista las solicitudes de Seerr enriquecidas en paralelo con título, año y póster."""
        raw = await self.seerr.get_requests(take=take, skip=skip, filter_status="all", sort="added")
        entries = [entry for entry in (raw.get("results") or []) if isinstance(entry, dict)]

        # Recopilar pares únicos (media_type, tmdb_id) para consultar metadatos sin duplicados
        unique_targets: list[tuple[MediaType, int]] = []
        seen_targets: set[tuple[MediaType, int]] = set()
        for entry in entries:
            media_obj = entry.get("media") or {}
            m_type = entry.get("type") or media_obj.get("mediaType")
            tmdb_id = media_obj.get("tmdbId")
            if m_type in ("movie", "tv") and isinstance(tmdb_id, int) and tmdb_id > 0:
                key: tuple[MediaType, int] = (m_type, tmdb_id)
                if key not in seen_targets:
                    seen_targets.add(key)
                    unique_targets.append(key)

        semaphore = asyncio.Semaphore(8)

        async def _fetch_meta(m_type: MediaType, tmdb_id: int) -> tuple[tuple[MediaType, int], dict[str, Any]]:
            async with semaphore:
                try:
                    data = (
                        await self.seerr.get_movie(tmdb_id)
                        if m_type == "movie"
                        else await self.seerr.get_tv(tmdb_id)
                    )
                    return ((m_type, tmdb_id), data if isinstance(data, dict) else {})
                except ServiceClientError:
                    return ((m_type, tmdb_id), {})

        meta_pairs = await asyncio.gather(*(_fetch_meta(mt, tid) for mt, tid in unique_targets))
        meta_by_key: dict[tuple[MediaType, int], dict[str, Any]] = dict(meta_pairs)

        items: list[UserRequestItem] = []
        for entry in entries:
            req_id = entry.get("id")
            media_obj = entry.get("media") or {}
            m_type = entry.get("type") or media_obj.get("mediaType")
            tmdb_id = media_obj.get("tmdbId")
            if not isinstance(req_id, int) or m_type not in ("movie", "tv") or not isinstance(tmdb_id, int):
                continue

            meta = meta_by_key.get((m_type, tmdb_id), {})
            if m_type == "movie":
                title = meta.get("title") or meta.get("originalTitle") or f"Película #{tmdb_id}"
                year = _extract_year(meta.get("releaseDate"))
            else:
                title = meta.get("name") or meta.get("originalName") or f"Serie #{tmdb_id}"
                year = _extract_year(meta.get("firstAirDate"))

            req_code = entry.get("status")
            req_state, req_label = REQUEST_STATUS_MAP.get(
                req_code if isinstance(req_code, int) else 1,
                ("pending", "Pendiente"),
            )

            media_status_code = media_obj.get("status")
            if media_status_code is None and isinstance(meta.get("mediaInfo"), dict):
                media_status_code = meta["mediaInfo"].get("status")
            availability, avail_label = _map_status(
                media_status_code if isinstance(media_status_code, int) else None
            )

            # Si la solicitud aún está pendiente o aprobada pero Seerr marca status 1, mostrar Pendiente/Procesando
            if availability == "unavailable":
                if req_state == "approved":
                    availability, avail_label = ("processing", "Procesando")
                elif req_state == "pending":
                    availability, avail_label = ("pending", "Pendiente")

            seasons_nums = sorted(
                {
                    int(s["seasonNumber"])
                    for s in (entry.get("seasons") or [])
                    if isinstance(s, dict) and isinstance(s.get("seasonNumber"), int) and s["seasonNumber"] > 0
                }
            )

            requested_by_obj = entry.get("requestedBy") or {}
            requested_by = (
                requested_by_obj.get("displayName")
                or requested_by_obj.get("username")
                or requested_by_obj.get("jellyfinUsername")
                or requested_by_obj.get("email")
            )

            items.append(
                UserRequestItem(
                    request_id=req_id,
                    media_id=tmdb_id,
                    media_type=m_type,
                    title=str(title),
                    year=year,
                    poster_url=_build_image_url(TMDB_POSTER_BASE, meta.get("posterPath")),
                    backdrop_url=_build_image_url(TMDB_BACKDROP_BASE, meta.get("backdropPath")),
                    rating=_round_rating(meta.get("voteAverage")),
                    availability=availability,
                    availability_label=avail_label,
                    request_status=req_state,
                    request_status_label=req_label,
                    requested_seasons=seasons_nums,
                    requested_by=str(requested_by).strip() if requested_by else None,
                    created_at=entry.get("createdAt") or entry.get("updatedAt"),
                    is_4k=bool(entry.get("is4k", False)),
                )
            )

        available_count = sum(
            1
            for item in items
            if item.request_status not in ("declined", "failed")
            and item.availability in ("available", "partially_available")
        )
        declined_count = sum(1 for item in items if item.request_status in ("declined", "failed"))
        in_progress_count = len(items) - available_count - declined_count

        return RequestsResponse(
            items=items,
            summary=RequestsSummary(
                total_count=len(items),
                in_progress_count=max(0, in_progress_count),
                available_count=available_count,
                declined_count=declined_count,
            ),
        )

    async def cancel_request(self, request_id: int) -> CancelRequestResponse:
        """Cancela/elimina una solicitud concreta en Seerr."""
        await self.seerr.delete_request(request_id)
        return CancelRequestResponse(
            success=True,
            request_id=request_id,
            message="Solicitud cancelada en Seerr.",
        )

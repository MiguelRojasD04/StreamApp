"""Servicio de búsqueda, detalle, diagnóstico de estado, solicitudes y borrado completo."""

import asyncio
from datetime import datetime, timezone
import logging
from typing import Any, Literal, Optional

logger = logging.getLogger(__name__)

from app.clients.arr_client import ArrClient
from app.clients.base import ServiceClientError, ServiceNotFoundError
from app.clients.qbittorrent_client import QBittorrentClient
from app.clients.seerr_client import SeerrClient
from app.schemas.media import (
    CancelRequestResponse,
    DeleteMediaResponse,
    DiagnosticStage,
    ForceMediaImportResponse,
    MediaAvailability,
    MediaDetailResponse,
    MediaDiagnostic,
    MediaRequestPayload,
    MediaRequestResponse,
    MediaSearchItem,
    MediaType,
    QualityTier,
    RequestState,
    RequestsResponse,
    RequestsSummary,
    SearchResponse,
    SeasonInfo,
    TriggerSearchResponse,
    UserRequestItem,
)
from app.services.downloads_service import (
    execute_manual_import_for_records,
    extract_alerts,
    format_speed,
)
from app.services.qbit_cleaner import collect_hashes_from_records, purge_torrents_from_qbit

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


def _parse_iso_datetime(raw: Optional[str]) -> Optional[datetime]:
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    try:
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        dt = datetime.fromisoformat(cleaned)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def _short_date(raw: Optional[str]) -> Optional[str]:
    dt = _parse_iso_datetime(raw)
    if dt:
        return dt.strftime("%d/%m/%Y")
    if isinstance(raw, str) and len(raw) >= 10:
        parts = raw[:10].split("-")
        if len(parts) == 3:
            return f"{parts[2]}/{parts[1]}/{parts[0]}"
    return None


FOUR_K_MARKERS = ("2160", "4k", "ultra-hd", "ultra hd", "ultrahd", "uhd")
HD_1080_MARKERS = ("1080", "full hd", "fullhd", "fhd")
HD_GENERIC_MARKERS = ("hd", "720")


def _is_4k_profile_name(name: str) -> bool:
    low = name.strip().lower()
    return any(marker in low for marker in FOUR_K_MARKERS)


def _match_quality_profile(
    profiles: list[dict[str, Any]],
    tier: QualityTier,
) -> Optional[tuple[int, str]]:
    """Selecciona el perfil de calidad de Radarr/Sonarr más adecuado para HD o 4K."""
    normalized: list[tuple[int, str, str]] = []
    for p in profiles:
        pid = p.get("id")
        pname = str(p.get("name") or "").strip()
        if isinstance(pid, int) and pid > 0 and pname:
            normalized.append((pid, pname, pname.lower()))

    if not normalized:
        return None

    if tier == "4k":
        # 1) Perfil puramente 4K / Ultra-HD / 2160p (sin 1080/720 en el nombre)
        for pid, pname, low in normalized:
            if _is_4k_profile_name(low) and "1080" not in low and "720" not in low:
                return (pid, pname)
        # 2) Perfil mixto que incluye 4K / 2160p (ej. "4K / 1080p")
        for pid, pname, low in normalized:
            if _is_4k_profile_name(low):
                return (pid, pname)
        return None

    # tier == "hd"
    # 1) Perfil explícito 1080p / Full HD sin marcadores 4K
    for pid, pname, low in normalized:
        if any(m in low for m in HD_1080_MARKERS) and not _is_4k_profile_name(low):
            return (pid, pname)
    # 2) Perfil genérico HD / 720p sin marcadores 4K
    for pid, pname, low in normalized:
        if any(m in low for m in HD_GENERIC_MARKERS) and not _is_4k_profile_name(low):
            return (pid, pname)
    return None


class MediaService:
    """Normaliza Seerr, diagnostica estados de Procesando y coordina borrados totales."""

    def __init__(
        self,
        seerr_client: SeerrClient,
        radarr_client: Optional[ArrClient] = None,
        sonarr_client: Optional[ArrClient] = None,
        qbit_client: Optional[QBittorrentClient] = None,
        *,
        radarr_hd_profile_id: Optional[int] = None,
        radarr_4k_profile_id: Optional[int] = None,
        sonarr_hd_profile_id: Optional[int] = None,
        sonarr_4k_profile_id: Optional[int] = None,
    ) -> None:
        self.seerr = seerr_client
        self.radarr = radarr_client
        self.sonarr = sonarr_client
        self.qbit = qbit_client
        self.radarr_hd_profile_id = radarr_hd_profile_id
        self.radarr_4k_profile_id = radarr_4k_profile_id
        self.sonarr_hd_profile_id = sonarr_hd_profile_id
        self.sonarr_4k_profile_id = sonarr_4k_profile_id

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

        for s_info in media_info.get("seasons") or []:
            if not isinstance(s_info, dict):
                continue
            s_num = s_info.get("seasonNumber")
            if isinstance(s_num, int):
                season_status_by_num[s_num] = _map_status(s_info.get("status"))

        for req in media_info.get("requests") or []:
            if not isinstance(req, dict):
                continue
            req_status = req.get("status")
            if req_status not in (1, 2):
                continue
            fallback_avail: MediaAvailability = "pending" if req_status == 1 else "processing"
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
                    poster_url=_build_image_url(TMDB_POSTER_BASE, raw_season.get("posterPath")),
                    availability=availability,
                    availability_label=label,
                    requestable=requestable,
                )
            )

        seasons.sort(key=lambda s: s.season_number)
        return seasons

    # =========================================================================
    # Diagnóstico detallado: ¿por qué está en "Procesando" / qué falta?
    # =========================================================================
    def _inspect_queue_state(
        self,
        matching_queue: list[dict[str, Any]],
        torrent_by_hash: dict[str, dict[str, Any]],
        arr_label: str,
    ) -> Optional[MediaDiagnostic]:
        """Analiza si el título está descargando, estancado o bloqueado al importar en la cola."""
        if not matching_queue:
            return None

        warnings: list[str] = []
        has_error = False
        has_warning = False
        stalled_count = 0
        total_speed = 0
        progresses: list[float] = []

        for rec in matching_queue:
            rec_alert, rec_level, rec_msgs = extract_alerts(rec)
            if rec_alert:
                if rec_level == "error":
                    has_error = True
                else:
                    has_warning = True
                for msg in rec_msgs:
                    if msg not in warnings:
                        warnings.append(msg)

            dl_hash = str(rec.get("downloadId") or "").strip().lower()
            torrent = torrent_by_hash.get(dl_hash) if dl_hash else None
            if torrent:
                q_state = str(torrent.get("state") or "").strip().lower()
                if q_state == "stalleddl":
                    stalled_count += 1
                total_speed += max(0, int(torrent.get("dlspeed") or 0))
                progresses.append(max(0.0, min(100.0, float(torrent.get("progress") or 0.0) * 100.0)))
            else:
                size = float(rec.get("size") or 0)
                left = float(rec.get("sizeleft") or 0)
                if size > 0:
                    progresses.append(max(0.0, min(100.0, ((size - left) / size) * 100.0)))

        avg_prog = (sum(progresses) / len(progresses)) if progresses else 0.0

        if has_error or has_warning:
            can_force_import = any(
                bool(str(rec.get("downloadId") or "").strip()) for rec in matching_queue
            )
            return MediaDiagnostic(
                stage="import_blocked",
                headline=f"Atascada al importar en {arr_label}",
                detail=warnings[0] if warnings else f"{arr_label} reporta un aviso que impide importar el archivo automáticamente.",
                active_queue_count=len(matching_queue),
                queue_warnings=warnings,
                can_trigger_search=False,
                can_force_import=can_force_import,
            )

        if stalled_count == len(matching_queue) and total_speed == 0:
            return MediaDiagnostic(
                stage="stalled",
                headline="Descarga estancada sin fuentes (0 B/s)",
                detail="El torrent está en qBittorrent pero no tiene semillas disponibles. Puedes cancelarlo con Blocklist para buscar otro release.",
                active_queue_count=len(matching_queue),
                queue_warnings=[],
                can_trigger_search=True,
            )

        speed_txt = format_speed(total_speed) if total_speed > 0 else "en cola"
        return MediaDiagnostic(
            stage="downloading",
            headline=f"Descargando ahora ({avg_prog:.0f}% · {speed_txt})",
            detail=f"Hay {len(matching_queue)} descarga(s) activa(s) en {arr_label} y qBittorrent. Se importará automáticamente al terminar.",
            active_queue_count=len(matching_queue),
            queue_warnings=[],
            can_trigger_search=False,
        )

    async def _build_diagnostic(
        self,
        *,
        media_type: MediaType,
        tmdb_id: int,
        raw: dict[str, Any],
        availability: MediaAvailability,
    ) -> Optional[MediaDiagnostic]:
        """Construye un diagnóstico preciso consultando Radarr/Sonarr y qBittorrent."""
        if availability == "unavailable":
            return None

        media_info = raw.get("mediaInfo") or {}
        requests = media_info.get("requests") or []
        if availability == "pending" and any(isinstance(r, dict) and r.get("status") == 1 for r in requests):
            return MediaDiagnostic(
                stage="pending_approval",
                headline="Pendiente de aprobación en Seerr",
                detail="La solicitud todavía no ha sido aprobada en Seerr, por lo que aún no se envió a Radarr/Sonarr.",
                can_trigger_search=False,
            )

        arr_client = self.radarr if media_type == "movie" else self.sonarr
        arr_label = "Radarr" if media_type == "movie" else "Sonarr"
        if not arr_client or not arr_client.is_configured:
            return None

        external_service_id = media_info.get("externalServiceId")
        external_ids = raw.get("externalIds") or {}
        tvdb_id = media_info.get("tvdbId") or external_ids.get("tvdbId")
        titles = [
            t
            for t in (raw.get("title"), raw.get("originalTitle"), raw.get("name"), raw.get("originalName"))
            if isinstance(t, str) and t.strip()
        ]

        # Consultar cola de *arr y torrents de qBittorrent en paralelo
        async def _safe_queue() -> list[dict[str, Any]]:
            try:
                return await arr_client.get_queue()
            except ServiceClientError:
                return []

        async def _safe_torrents() -> list[dict[str, Any]]:
            if not self.qbit or not self.qbit.is_configured:
                return []
            try:
                return await self.qbit.get_torrents()
            except ServiceClientError:
                return []

        async def _safe_arr_entry() -> Optional[dict[str, Any]]:
            try:
                if isinstance(external_service_id, int) and external_service_id > 0:
                    entry = (
                        await arr_client.get_movie_by_id(external_service_id)
                        if media_type == "movie"
                        else await arr_client.get_series_by_id(external_service_id)
                    )
                    if entry:
                        return entry
            except ServiceClientError:
                pass
            try:
                if media_type == "movie":
                    return await arr_client.find_movie_by_tmdb(tmdb_id)
                return await arr_client.find_series(
                    tvdb_id=int(tvdb_id) if isinstance(tvdb_id, int) else None,
                    tmdb_id=tmdb_id,
                    titles=titles,
                )
            except ServiceClientError:
                return None

        arr_entry, arr_queue, qbit_torrents = await asyncio.gather(
            _safe_arr_entry(),
            _safe_queue(),
            _safe_torrents(),
        )

        torrent_by_hash: dict[str, dict[str, Any]] = {}
        for t in qbit_torrents:
            if isinstance(t, dict):
                for key in ("hash", "infohash_v1", "infohash_v2"):
                    h = str(t.get(key) or "").strip().lower()
                    if h:
                        torrent_by_hash[h] = t

        if not arr_entry or not isinstance(arr_entry.get("id"), int):
            if availability == "available":
                return None
            return MediaDiagnostic(
                stage="not_in_arr",
                headline=f"No figura en {arr_label}",
                detail=f"Seerr la marca como «{STATUS_MAP.get(media_info.get('status') or 3, ('processing', 'Procesando'))[1]}», pero no existe en {arr_label}. Puede haber fallado el envío o haberse borrado manualmente.",
                can_trigger_search=False,
            )

        arr_id = int(arr_entry["id"])
        id_key = "movieId" if media_type == "movie" else "seriesId"
        matching_queue = [rec for rec in arr_queue if isinstance(rec, dict) and rec.get(id_key) == arr_id]

        # 1. Si hay algo en la cola activa (descargando, estancado o aviso al importar)
        queue_diag = self._inspect_queue_state(matching_queue, torrent_by_hash, arr_label)

        # 2. Caso PELÍCULA (Radarr)
        if media_type == "movie":
            if queue_diag:
                return queue_diag

            has_file = bool(arr_entry.get("hasFile"))
            if has_file:
                if availability == "available":
                    return None
                return MediaDiagnostic(
                    stage="waiting_sync",
                    headline="Ya descargada en Radarr (esperando sync)",
                    detail="Radarr ya tiene el archivo importado en el servidor. Aparecerá como «Disponible» en cuanto Jellyfin/Seerr sincronicen la biblioteca.",
                    can_trigger_search=False,
                )

            monitored = bool(arr_entry.get("monitored", True))
            if not monitored:
                return MediaDiagnostic(
                    stage="unmonitored",
                    headline="No está monitorizada en Radarr",
                    detail="La película existe en Radarr pero tiene la monitorización desactivada, por lo que no se busca automáticamente.",
                    can_trigger_search=True,
                )

            is_available_release = arr_entry.get("isAvailable")
            radarr_status = str(arr_entry.get("status") or "").strip().lower()
            digital_date = _short_date(arr_entry.get("digitalRelease") or arr_entry.get("physicalRelease") or arr_entry.get("inCinemas"))
            if is_available_release is False or radarr_status in ("announced", "tba", "incinemas"):
                when_txt = f" Fecha estimada: {digital_date}." if digital_date else ""
                return MediaDiagnostic(
                    stage="unreleased",
                    headline="Aún no estrenada en digital",
                    detail=f"Radarr la tiene monitorizada y la descargará automáticamente cuando salga un release.{when_txt}",
                    next_air_date=digital_date,
                    can_trigger_search=False,
                )

            return MediaDiagnostic(
                stage="missing_release",
                headline="Sin release válido en indexadores",
                detail="Radarr no ha encontrado aún un torrent que cumpla tu perfil de calidad/idioma. Puedes relanzar la búsqueda manual ahora.",
                can_trigger_search=True,
            )

        # 3. Caso SERIE (Sonarr): inspeccionar episodio a episodio
        episodes: list[dict[str, Any]] = []
        try:
            episodes = await arr_client.get_series_episodes(arr_id)
        except ServiceClientError:
            episodes = []

        now_utc = datetime.now(timezone.utc)
        missing_codes: list[str] = []
        downloaded_count = 0
        aired_count = 0
        upcoming_count = 0
        next_air_dt: Optional[datetime] = None
        unmonitored_missing = 0

        for ep in episodes:
            s_num = ep.get("seasonNumber")
            e_num = ep.get("episodeNumber")
            if not isinstance(s_num, int) or s_num <= 0 or not isinstance(e_num, int):
                continue

            has_file = bool(ep.get("hasFile"))
            monitored = bool(ep.get("monitored", False))
            air_dt = _parse_iso_datetime(ep.get("airDateUtc") or ep.get("airDate"))

            if has_file:
                downloaded_count += 1
                aired_count += 1
                continue

            if air_dt is None or air_dt > now_utc:
                upcoming_count += 1
                if air_dt and (next_air_dt is None or air_dt < next_air_dt):
                    next_air_dt = air_dt
                continue

            # Episodio ya emitido y sin archivo
            aired_count += 1
            if monitored:
                missing_codes.append(f"S{s_num:02d}E{e_num:02d}")
            else:
                unmonitored_missing += 1

        next_air_str = next_air_dt.strftime("%d/%m/%Y") if next_air_dt else None

        # Si hay algo descargando o bloqueado en cola, enriquecer con los contadores de episodios
        if queue_diag:
            queue_diag.missing_episodes = missing_codes[:12]
            queue_diag.missing_episodes_total = len(missing_codes)
            queue_diag.downloaded_episodes_count = downloaded_count
            queue_diag.aired_episodes_count = aired_count
            queue_diag.upcoming_episodes_count = upcoming_count
            queue_diag.next_air_date = next_air_str
            return queue_diag

        if missing_codes:
            return MediaDiagnostic(
                stage="missing_release",
                headline=f"Faltan {len(missing_codes)} episodio(s) por descargar",
                detail=f"Sonarr tiene {downloaded_count} de {aired_count} episodios emitidos y no ha encontrado release válido para los que faltan.",
                missing_episodes=missing_codes[:12],
                missing_episodes_total=len(missing_codes),
                downloaded_episodes_count=downloaded_count,
                aired_episodes_count=aired_count,
                upcoming_episodes_count=upcoming_count,
                next_air_date=next_air_str,
                can_trigger_search=True,
            )

        if upcoming_count > 0:
            next_txt = f" Próximo episodio: {next_air_str}." if next_air_str else ""
            if availability == "available":
                return None
            return MediaDiagnostic(
                stage="unreleased",
                headline=f"Esperando {upcoming_count} episodio(s) por emitir",
                detail=f"Ya tienes {downloaded_count} episodio(s) descargados; el resto todavía no se ha emitido.{next_txt}",
                downloaded_episodes_count=downloaded_count,
                aired_episodes_count=aired_count,
                upcoming_episodes_count=upcoming_count,
                next_air_date=next_air_str,
                can_trigger_search=False,
            )

        if unmonitored_missing > 0 and downloaded_count == 0:
            return MediaDiagnostic(
                stage="unmonitored",
                headline="Episodios sin monitorizar en Sonarr",
                detail=f"Hay {unmonitored_missing} episodio(s) emitidos que no están marcados como monitorizados en Sonarr.",
                downloaded_episodes_count=downloaded_count,
                aired_episodes_count=aired_count,
                can_trigger_search=True,
            )

        if downloaded_count > 0 and availability != "available":
            return MediaDiagnostic(
                stage="waiting_sync",
                headline="Episodios descargados (esperando sync)",
                detail=f"Sonarr tiene {downloaded_count} episodio(s) importados en disco. Seerr los marcará como «Disponible» tras el próximo escaneo de Jellyfin.",
                downloaded_episodes_count=downloaded_count,
                aired_episodes_count=aired_count,
                can_trigger_search=False,
            )

        return None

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

        diagnostic = await self._build_diagnostic(
            media_type=media_type,
            tmdb_id=tmdb_id,
            raw=raw,
            availability=availability,
        )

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
            diagnostic=diagnostic,
        )

    async def _resolve_quality_routing(
        self,
        media_type: MediaType,
        tier: QualityTier,
    ) -> tuple[bool, Optional[int], Optional[int], Optional[str], Optional[str]]:
        """
        Resuelve cómo enviar la calidad (HD o 4K) a Seerr sin romper setups de servidor único.
        Devuelve (seerr_is_4k, server_id, profile_id, root_folder, profile_name).
        """
        arr_client = self.radarr if media_type == "movie" else self.sonarr
        arr_label = "Radarr" if media_type == "movie" else "Sonarr"

        explicit_profile_id: Optional[int]
        if media_type == "movie":
            explicit_profile_id = self.radarr_4k_profile_id if tier == "4k" else self.radarr_hd_profile_id
        else:
            explicit_profile_id = self.sonarr_4k_profile_id if tier == "4k" else self.sonarr_hd_profile_id

        async def _safe_seerr_servers() -> list[dict[str, Any]]:
            try:
                return (
                    await self.seerr.get_radarr_servers()
                    if media_type == "movie"
                    else await self.seerr.get_sonarr_servers()
                )
            except ServiceClientError:
                return []

        async def _safe_arr_profiles() -> list[dict[str, Any]]:
            if not arr_client or not arr_client.is_configured:
                return []
            try:
                return await arr_client.get_quality_profiles()
            except ServiceClientError:
                return []

        seerr_servers, arr_profiles = await asyncio.gather(
            _safe_seerr_servers(),
            _safe_arr_profiles(),
        )

        profiles_by_id = {
            int(p["id"]): str(p.get("name") or "").strip()
            for p in arr_profiles
            if isinstance(p.get("id"), int) and p.get("name")
        }

        srv_4k = next(
            (s for s in seerr_servers if s.get("is4k") is True and s.get("isDefault") is True),
            None,
        ) or next((s for s in seerr_servers if s.get("is4k") is True), None)

        srv_hd = next(
            (s for s in seerr_servers if not s.get("is4k") and s.get("isDefault") is True),
            None,
        ) or next((s for s in seerr_servers if not s.get("is4k")), None)

        # 1) Si el usuario pidió 4K y Seerr tiene servidor 4K dedicado (sin override de perfil en servidor único)
        if tier == "4k" and srv_4k is not None and explicit_profile_id is None:
            srv_id = srv_4k.get("id") if isinstance(srv_4k.get("id"), int) else None
            root_dir = str(srv_4k.get("activeDirectory") or "").strip() or None
            active_pid = srv_4k.get("activeProfileId")
            pname = (
                profiles_by_id.get(active_pid)
                if isinstance(active_pid, int)
                else None
            ) or str(srv_4k.get("name") or "Servidor 4K")
            return (True, srv_id, None, root_dir, pname)

        # 2) Servidor único (el caso habitual): enrutar vía serverId por defecto + profileId
        default_server = srv_hd
        server_id = (
            int(default_server["id"])
            if default_server and isinstance(default_server.get("id"), int)
            else None
        )
        root_folder = (
            str(default_server.get("activeDirectory") or "").strip() or None
            if default_server
            else None
        )

        # 2a) Override explícito vía variables de entorno (.env)
        if explicit_profile_id is not None:
            pname = profiles_by_id.get(explicit_profile_id) or f"Perfil #{explicit_profile_id}"
            return (False, server_id, explicit_profile_id, root_folder, pname)

        # 2b) Auto-detección por nombre del perfil de calidad en Radarr/Sonarr
        matched = _match_quality_profile(arr_profiles, tier)
        if matched is not None:
            pid, pname = matched
            return (False, server_id, pid, root_folder, pname)

        # 2c) Si pidieron 4K pero no hay ni servidor 4K en Seerr ni perfil 4K/2160p/Ultra-HD en Radarr/Sonarr
        if tier == "4k":
            if arr_profiles:
                env_var = "RADARR_4K_PROFILE_ID" if media_type == "movie" else "SONARR_4K_PROFILE_ID"
                raise ValueError(
                    f"No se encontró un perfil 4K/2160p/Ultra-HD en {arr_label} ni un servidor 4K en Seerr. "
                    f"Crea un perfil 4K en {arr_label} o configura {env_var} en .env."
                )
            # Si no pudimos consultar los perfiles de *arr (ej. servicio no configurado), delegar is4k=True a Seerr
            return (True, None, None, None, "4K")

        # Para HD sin perfil explícito encontrado, usar el perfil por defecto configurado en Seerr
        return (False, server_id, None, root_folder, None)

    async def create_request(self, payload: MediaRequestPayload) -> MediaRequestResponse:
        seasons_arg = payload.seasons
        if payload.media_type == "tv" and isinstance(seasons_arg, list) and len(seasons_arg) == 0:
            raise ValueError("Debes seleccionar al menos una temporada para solicitar la serie.")

        requested_tier: QualityTier = (
            payload.quality
            if payload.quality is not None
            else ("4k" if payload.is_4k else "hd")
        )

        tvdb_id: Optional[int] = None
        if payload.media_type == "tv":
            try:
                tv_raw = await self.seerr.get_tv(payload.media_id)
                ext = tv_raw.get("externalIds") or {}
                raw_tvdb = ext.get("tvdbId") or (tv_raw.get("mediaInfo") or {}).get("tvdbId")
                if isinstance(raw_tvdb, int) and raw_tvdb > 0:
                    tvdb_id = raw_tvdb
            except ServiceClientError:
                tvdb_id = None

        seerr_is_4k, server_id, profile_id, root_folder, profile_name = (
            await self._resolve_quality_routing(payload.media_type, requested_tier)
        )

        try:
            result = await self.seerr.create_request(
                media_type=payload.media_type,
                media_id=payload.media_id,
                seasons=seasons_arg,
                is_4k=seerr_is_4k,
                tvdb_id=tvdb_id,
                server_id=server_id,
                profile_id=profile_id,
                root_folder=root_folder,
            )
        except ServiceClientError as exc:
            logger.warning(
                "Error creando solicitud en Seerr (type=%s, id=%s, seasons=%s, quality=%s, profile_id=%s, is4k=%s, tvdb_id=%s): %s",
                payload.media_type,
                payload.media_id,
                seasons_arg,
                requested_tier,
                profile_id,
                seerr_is_4k,
                tvdb_id,
                exc.message,
            )
            raise

        request_id = result.get("id") if isinstance(result, dict) else None
        status_code = result.get("status") if isinstance(result, dict) else None
        status_text = "approved" if status_code == 2 else "pending"

        kind_label = "Película" if payload.media_type == "movie" else "Serie"
        tier_label = "4K" if requested_tier == "4k" else "HD"
        profile_suffix = f" ({profile_name})" if profile_name else ""
        return MediaRequestResponse(
            success=True,
            request_id=request_id if isinstance(request_id, int) else None,
            media_type=payload.media_type,
            media_id=payload.media_id,
            status=status_text,
            quality=requested_tier,
            profile_name=profile_name,
            message=f"{kind_label} solicitada en {tier_label}{profile_suffix}.",
        )

    async def _resolve_arr_target(
        self,
        *,
        media_type: MediaType,
        tmdb_id: int,
    ) -> tuple[ArrClient, str, int]:
        """Resuelve el cliente (*arr), nombre legible y su ID interno para una película o serie."""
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
        external_service_id = media_info.get("externalServiceId")
        external_ids = raw.get("externalIds") or {}
        tvdb_id = media_info.get("tvdbId") or external_ids.get("tvdbId")
        titles = [
            t
            for t in (raw.get("title"), raw.get("originalTitle"), raw.get("name"), raw.get("originalName"))
            if isinstance(t, str) and t.strip()
        ]

        arr_client = self.radarr if media_type == "movie" else self.sonarr
        arr_label = "Radarr" if media_type == "movie" else "Sonarr"
        if not arr_client or not arr_client.is_configured:
            raise ValueError(f"{arr_label} no está configurado en el servidor.")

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
                    titles=titles,
                )
            )
            if found and isinstance(found.get("id"), int):
                arr_id = int(found["id"])

        if arr_id is None:
            raise ServiceNotFoundError(arr_label.lower(), f"No se encontró este título en {arr_label}.")

        return (arr_client, arr_label, arr_id)

    async def trigger_arr_search(self, *, media_type: MediaType, tmdb_id: int) -> TriggerSearchResponse:
        """Lanza una búsqueda manual inmediata en Radarr o Sonarr para un título faltante."""
        arr_client, _, arr_id = await self._resolve_arr_target(
            media_type=media_type,
            tmdb_id=tmdb_id,
        )

        if media_type == "movie":
            await arr_client.trigger_movie_search(arr_id)
            return TriggerSearchResponse(
                success=True,
                service="radarr",
                message="Búsqueda lanzada en Radarr. Si encuentra un release válido aparecerá en Descargas.",
            )

        await arr_client.trigger_series_search(arr_id)
        return TriggerSearchResponse(
            success=True,
            service="sonarr",
            message="Búsqueda de episodios faltantes lanzada en Sonarr.",
        )

    async def force_arr_import(
        self,
        *,
        media_type: MediaType,
        tmdb_id: int,
    ) -> ForceMediaImportResponse:
        """Fuerza la importación manual en Radarr/Sonarr desde la vista de detalle."""
        arr_client, arr_label, arr_id = await self._resolve_arr_target(
            media_type=media_type,
            tmdb_id=tmdb_id,
        )
        source: Literal["radarr", "sonarr"] = "radarr" if media_type == "movie" else "sonarr"
        id_key = "movieId" if media_type == "movie" else "seriesId"

        queue = await arr_client.get_queue()
        matching_records = [
            rec
            for rec in queue
            if isinstance(rec, dict)
            and rec.get(id_key) == arr_id
            and str(rec.get("downloadId") or "").strip()
        ]
        if not matching_records:
            raise ValueError(
                f"No hay ninguna descarga atascada en la cola de {arr_label} para importar."
            )

        imported_count, cmd_id = await execute_manual_import_for_records(
            arr_client, source, matching_records
        )
        return ForceMediaImportResponse(
            success=True,
            service=source,
            imported_files=imported_count,
            command_id=cmd_id,
            message=f"Importación forzada enviada a {arr_label} ({imported_count} archivo(s)). En unos segundos aparecerá disponible.",
        )

    # =========================================================================
    # Borrado TOTAL: Radarr/Sonarr (disco) + Cola + Historial completo qBittorrent + Seerr
    # =========================================================================
    async def delete_media_completely(
        self,
        *,
        media_type: MediaType,
        tmdb_id: int,
        delete_files: bool = True,
    ) -> DeleteMediaResponse:
        """Elimina película/serie por completo de Radarr/Sonarr (disco), qBittorrent (activos y seeding) y Seerr."""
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

        titles = [
            t
            for t in (raw.get("title"), raw.get("originalTitle"), raw.get("name"), raw.get("originalName"))
            if isinstance(t, str) and t.strip()
        ]
        year = _extract_year(raw.get("releaseDate") if media_type == "movie" else raw.get("firstAirDate"))

        deleted_from_arr = False
        deleted_from_seerr = False
        removed_queue_items = 0
        removed_torrents = 0
        known_hashes: set[str] = set()
        queue_release_names: list[str] = []
        actions: list[str] = []

        # 1. Localizar en Radarr/Sonarr y recopilar TODOS los hashes (historial + cola activa)
        arr_client = self.radarr if media_type == "movie" else self.sonarr
        arr_label = "Radarr" if media_type == "movie" else "Sonarr"
        arr_id: Optional[int] = None
        queue_ids_to_delete: list[int] = []

        if arr_client and arr_client.is_configured:
            arr_entry: Optional[dict[str, Any]] = None
            if isinstance(external_service_id, int) and external_service_id > 0:
                try:
                    arr_entry = (
                        await arr_client.get_movie_by_id(external_service_id)
                        if media_type == "movie"
                        else await arr_client.get_series_by_id(external_service_id)
                    )
                except ServiceClientError:
                    arr_entry = None

            if arr_entry is None:
                try:
                    arr_entry = (
                        await arr_client.find_movie_by_tmdb(tmdb_id)
                        if media_type == "movie"
                        else await arr_client.find_series(
                            tvdb_id=int(tvdb_id) if isinstance(tvdb_id, int) else None,
                            tmdb_id=tmdb_id,
                            titles=titles,
                        )
                    )
                except ServiceClientError:
                    arr_entry = None

            if arr_entry and isinstance(arr_entry.get("id"), int):
                arr_id = int(arr_entry["id"])
                for key in ("title", "originalTitle", "sortTitle"):
                    val = arr_entry.get(key)
                    if isinstance(val, str) and val.strip() and val not in titles:
                        titles.append(val.strip())
                if not year and isinstance(arr_entry.get("year"), int):
                    year = str(arr_entry["year"])

                # 1a. Recopilar hashes del HISTORIAL COMPLETO (incluye torrents ya terminados/seeding)
                try:
                    history = (
                        await arr_client.get_movie_history(arr_id)
                        if media_type == "movie"
                        else await arr_client.get_series_history(arr_id)
                    )
                    known_hashes.update(collect_hashes_from_records(history))
                except ServiceClientError:
                    pass

                # 1b. Inspeccionar cola activa ANTES de eliminar nada (para no perder los hashes en qBittorrent)
                try:
                    queue = await arr_client.get_queue()
                    match_key = "movieId" if media_type == "movie" else "seriesId"
                    matching = [
                        rec
                        for rec in queue
                        if isinstance(rec, dict) and rec.get(match_key) == arr_id and rec.get("id") is not None
                    ]
                    if matching:
                        known_hashes.update(collect_hashes_from_records(matching))
                        queue_ids_to_delete = [int(rec["id"]) for rec in matching]
                        for rec in matching:
                            rec_title = str(rec.get("title") or "").strip()
                            if rec_title and rec_title not in queue_release_names:
                                queue_release_names.append(rec_title)
                except ServiceClientError:
                    pass

        # 2. PRIMERO purgar en qBittorrent (stop + deleteFiles=true) antes de que Radarr/Sonarr toque la cola
        removed_torrents = await purge_torrents_from_qbit(
            self.qbit,
            known_hashes=known_hashes,
            media_type=media_type,
            titles=titles,
            year=year,
            exact_names=queue_release_names,
            delete_files=delete_files,
        )
        if removed_torrents > 0:
            actions.append(
                f"{removed_torrents} torrent(s) borrados en qBittorrent"
            )

        # 3. DESPUÉS limpiar la cola activa y eliminar película/serie de Radarr/Sonarr (con deleteFiles=true)
        if arr_client and arr_client.is_configured and arr_id is not None:
            if queue_ids_to_delete:
                try:
                    await arr_client.delete_queue_items(
                        queue_ids_to_delete,
                        remove_from_client=delete_files,
                        blocklist=False,
                    )
                    removed_queue_items = len(queue_ids_to_delete)
                    if removed_torrents == 0:
                        actions.append("descarga activa eliminada")
                except ServiceClientError:
                    pass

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

        # 4. Limpiar solicitudes y registro de media en Seerr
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

        logger.info(
            "Borrado total media (type=%s, tmdb=%s, arr_id=%s, delete_files=%s): arr=%s, queue=%d, qbit=%d, seerr=%s",
            media_type,
            tmdb_id,
            arr_id,
            delete_files,
            deleted_from_arr,
            removed_queue_items,
            removed_torrents,
            deleted_from_seerr,
        )

        kind_label = "Película" if media_type == "movie" else "Serie"
        if not deleted_from_arr and not deleted_from_seerr and removed_queue_items == 0 and removed_torrents == 0:
            message = f"{kind_label} no encontrada en {arr_label}, qBittorrent ni Seerr (ya estaba eliminada)."
        else:
            message = f"{kind_label} eliminada por completo ({', '.join(actions)})."

        return DeleteMediaResponse(
            success=True,
            media_type=media_type,
            media_id=tmdb_id,
            deleted_from_arr=deleted_from_arr,
            deleted_from_seerr=deleted_from_seerr,
            removed_queue_items=removed_queue_items,
            removed_torrents=removed_torrents,
            message=message,
        )

    # =========================================================================
    # Listado de Solicitudes enriquecido con motivo de Procesando
    # =========================================================================
    def _quick_request_reason(
        self,
        *,
        m_type: MediaType,
        tmdb_id: int,
        tvdb_id: Optional[int],
        ext_id: Optional[int],
        req_state: RequestState,
        availability: MediaAvailability,
        movies_by_tmdb: dict[int, dict[str, Any]],
        movies_by_id: dict[int, dict[str, Any]],
        series_by_tvdb: dict[int, dict[str, Any]],
        series_by_tmdb: dict[int, dict[str, Any]],
        series_by_id: dict[int, dict[str, Any]],
        radarr_queue_by_movie: dict[int, list[dict[str, Any]]],
        sonarr_queue_by_series: dict[int, list[dict[str, Any]]],
        torrent_by_hash: dict[str, dict[str, Any]],
    ) -> tuple[Optional[DiagnosticStage], Optional[str]]:
        """Calcula en O(1) un motivo corto y claro de por qué una solicitud sigue en proceso."""
        if req_state in ("declined", "failed"):
            return (None, "Solicitud rechazada o con error en Seerr")
        if availability == "available":
            return ("complete", None)
        if req_state == "pending":
            return ("pending_approval", "Pendiente de aprobación en Seerr")

        if m_type == "movie":
            entry = (movies_by_id.get(ext_id) if ext_id else None) or movies_by_tmdb.get(tmdb_id)
            if not entry:
                return ("not_in_arr", "No figura en Radarr todavía")
            arr_id = entry.get("id")
            q_items = radarr_queue_by_movie.get(arr_id, []) if isinstance(arr_id, int) else []
            if q_items:
                diag = self._inspect_queue_state(q_items, torrent_by_hash, "Radarr")
                if diag:
                    return (diag.stage, diag.headline)
            if entry.get("hasFile"):
                return ("waiting_sync", "Ya descargada · esperando sync con Jellyfin")
            if not entry.get("monitored", True):
                return ("unmonitored", "Sin monitorizar en Radarr")
            if entry.get("isAvailable") is False or str(entry.get("status") or "").lower() in ("announced", "tba", "incinemas"):
                rel = _short_date(entry.get("digitalRelease") or entry.get("physicalRelease") or entry.get("inCinemas"))
                return ("unreleased", f"Aún no estrenada{f' ({rel})' if rel else ''}")
            return ("missing_release", "Sin release válido encontrado en Radarr")

        # Serie en Sonarr
        entry = (
            (series_by_id.get(ext_id) if ext_id else None)
            or (series_by_tvdb.get(tvdb_id) if tvdb_id else None)
            or series_by_tmdb.get(tmdb_id)
        )
        if not entry:
            return ("not_in_arr", "No figura en Sonarr todavía")

        arr_id = entry.get("id")
        q_items = sonarr_queue_by_series.get(arr_id, []) if isinstance(arr_id, int) else []
        if q_items:
            diag = self._inspect_queue_state(q_items, torrent_by_hash, "Sonarr")
            if diag:
                return (diag.stage, diag.headline)

        stats = entry.get("statistics") or {}
        ep_files = int(stats.get("episodeFileCount") or 0)
        ep_aired = int(stats.get("episodeCount") or 0)
        ep_total = int(stats.get("totalEpisodeCount") or 0)

        if ep_aired > ep_files:
            missing = ep_aired - ep_files
            return ("missing_release", f"Faltan {missing} de {ep_aired} episodios en Sonarr")
        if ep_total > ep_aired:
            upcoming = ep_total - ep_aired
            return ("unreleased", f"Esperando {upcoming} episodio(s) por emitir")
        if ep_files > 0:
            return ("waiting_sync", f"{ep_files} eps descargados · esperando sync Jellyfin")
        if not entry.get("monitored", True):
            return ("unmonitored", "Sin monitorizar en Sonarr")
        return ("missing_release", "Sin release válido encontrado en Sonarr")

    async def list_requests(self, *, take: int = 50, skip: int = 0) -> RequestsResponse:
        """Lista solicitudes de Seerr enriquecidas con metadatos TMDB y motivo real de Procesando."""
        raw = await self.seerr.get_requests(take=take, skip=skip, filter_status="all", sort="added")
        entries = [entry for entry in (raw.get("results") or []) if isinstance(entry, dict)]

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

        async def _safe_call(coro: Any) -> list[dict[str, Any]]:
            try:
                res = await coro
                return res if isinstance(res, list) else []
            except Exception:  # noqa: BLE001
                return []

        meta_task = asyncio.gather(*(_fetch_meta(mt, tid) for mt, tid in unique_targets))
        radarr_movies_task = _safe_call(self.radarr.get_movies()) if (self.radarr and self.radarr.is_configured) else asyncio.sleep(0, result=[])
        sonarr_series_task = _safe_call(self.sonarr.get_all_series()) if (self.sonarr and self.sonarr.is_configured) else asyncio.sleep(0, result=[])
        radarr_profiles_task = _safe_call(self.radarr.get_quality_profiles()) if (self.radarr and self.radarr.is_configured) else asyncio.sleep(0, result=[])
        sonarr_profiles_task = _safe_call(self.sonarr.get_quality_profiles()) if (self.sonarr and self.sonarr.is_configured) else asyncio.sleep(0, result=[])
        radarr_q_task = _safe_call(self.radarr.get_queue()) if (self.radarr and self.radarr.is_configured) else asyncio.sleep(0, result=[])
        sonarr_q_task = _safe_call(self.sonarr.get_queue()) if (self.sonarr and self.sonarr.is_configured) else asyncio.sleep(0, result=[])
        qbit_task = _safe_call(self.qbit.get_torrents()) if (self.qbit and self.qbit.is_configured) else asyncio.sleep(0, result=[])

        (
            meta_pairs,
            radarr_movies,
            sonarr_series,
            radarr_profiles,
            sonarr_profiles,
            radarr_q,
            sonarr_q,
            qbit_torrents,
        ) = await asyncio.gather(
            meta_task,
            radarr_movies_task,
            sonarr_series_task,
            radarr_profiles_task,
            sonarr_profiles_task,
            radarr_q_task,
            sonarr_q_task,
            qbit_task,
        )

        meta_by_key: dict[tuple[MediaType, int], dict[str, Any]] = dict(meta_pairs)
        radarr_profile_names = {
            int(p["id"]): str(p.get("name") or "").strip()
            for p in radarr_profiles
            if isinstance(p.get("id"), int) and p.get("name")
        }
        sonarr_profile_names = {
            int(p["id"]): str(p.get("name") or "").strip()
            for p in sonarr_profiles
            if isinstance(p.get("id"), int) and p.get("name")
        }

        movies_by_tmdb = {int(m["tmdbId"]): m for m in radarr_movies if isinstance(m.get("tmdbId"), int)}
        movies_by_id = {int(m["id"]): m for m in radarr_movies if isinstance(m.get("id"), int)}
        series_by_tvdb = {int(s["tvdbId"]): s for s in sonarr_series if isinstance(s.get("tvdbId"), int)}
        series_by_tmdb = {int(s["tmdbId"]): s for s in sonarr_series if isinstance(s.get("tmdbId"), int)}
        series_by_id = {int(s["id"]): s for s in sonarr_series if isinstance(s.get("id"), int)}

        radarr_queue_by_movie: dict[int, list[dict[str, Any]]] = {}
        for rec in radarr_q:
            if isinstance(rec.get("movieId"), int):
                radarr_queue_by_movie.setdefault(int(rec["movieId"]), []).append(rec)

        sonarr_queue_by_series: dict[int, list[dict[str, Any]]] = {}
        for rec in sonarr_q:
            if isinstance(rec.get("seriesId"), int):
                sonarr_queue_by_series.setdefault(int(rec["seriesId"]), []).append(rec)

        torrent_by_hash: dict[str, dict[str, Any]] = {}
        for t in qbit_torrents:
            if isinstance(t, dict):
                for key in ("hash", "infohash_v1", "infohash_v2"):
                    h = str(t.get(key) or "").strip().lower()
                    if h:
                        torrent_by_hash[h] = t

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

            tvdb_id = media_obj.get("tvdbId") or (meta.get("externalIds") or {}).get("tvdbId")
            ext_id = media_obj.get("externalServiceId")

            status_stage, status_reason = self._quick_request_reason(
                m_type=m_type,
                tmdb_id=tmdb_id,
                tvdb_id=int(tvdb_id) if isinstance(tvdb_id, int) else None,
                ext_id=int(ext_id) if isinstance(ext_id, int) else None,
                req_state=req_state,
                availability=availability,
                movies_by_tmdb=movies_by_tmdb,
                movies_by_id=movies_by_id,
                series_by_tvdb=series_by_tvdb,
                series_by_tmdb=series_by_tmdb,
                series_by_id=series_by_id,
                radarr_queue_by_movie=radarr_queue_by_movie,
                sonarr_queue_by_series=sonarr_queue_by_series,
                torrent_by_hash=torrent_by_hash,
            )

            entry_is_4k = bool(entry.get("is4k", False))
            req_profile_id = entry.get("profileId")
            profile_map = radarr_profile_names if m_type == "movie" else sonarr_profile_names
            explicit_4k_id = self.radarr_4k_profile_id if m_type == "movie" else self.sonarr_4k_profile_id
            if not entry_is_4k and isinstance(req_profile_id, int):
                if explicit_4k_id is not None and req_profile_id == explicit_4k_id:
                    entry_is_4k = True
                elif req_profile_id in profile_map and _is_4k_profile_name(profile_map[req_profile_id]):
                    entry_is_4k = True
            quality_label = "4K" if entry_is_4k else "HD"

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
                    is_4k=entry_is_4k,
                    quality_label=quality_label,
                    status_stage=status_stage,
                    status_reason=status_reason,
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

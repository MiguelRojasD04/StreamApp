"""Servicio de agregación, cruce de colas (Radarr + Sonarr + qBittorrent) y borrado."""

import asyncio
from datetime import datetime, timezone
import re
from typing import Any, Literal, Optional

from app.clients.arr_client import ArrClient
from app.clients.base import ServiceClientError, ServiceNotConfiguredError, ServiceNotFoundError
from app.clients.qbittorrent_client import QBittorrentClient
from app.clients.seerr_client import SeerrClient
from app.schemas.downloads import (
    DeleteDownloadResponse,
    DownloadItem,
    DownloadSource,
    DownloadsResponse,
    DownloadsSummary,
    DownloadState,
    ForceImportResponse,
    ServiceStatusNote,
)
from app.services.qbit_cleaner import collect_hashes_from_records, purge_torrents_from_qbit

# Patrones para inferir idiomas cuando Radarr/Sonarr devuelve languages vacío
LANGUAGE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Multi", re.compile(r"(?<![a-zA-Z0-9])(multi|multilang)(?![a-zA-Z0-9])", re.IGNORECASE)),
    ("Dual", re.compile(r"(?<![a-zA-Z0-9])(dual|dual[ ._-]?audio)(?![a-zA-Z0-9])", re.IGNORECASE)),
    (
        "Spanish",
        re.compile(
            r"(?<![a-zA-Z0-9])(spanish|espanol|español|castellano|latino|spa|esp|lat)(?![a-zA-Z0-9])",
            re.IGNORECASE,
        ),
    ),
    ("VOSE", re.compile(r"(?<![a-zA-Z0-9])(vose|sub[ ._-]?esp)(?![a-zA-Z0-9])", re.IGNORECASE)),
    ("English", re.compile(r"(?<![a-zA-Z0-9])(english|eng)(?![a-zA-Z0-9])", re.IGNORECASE)),
    ("Catalan", re.compile(r"(?<![a-zA-Z0-9])(catalan|catala|cat)(?![a-zA-Z0-9])", re.IGNORECASE)),
    ("French", re.compile(r"(?<![a-zA-Z0-9])(french|vff|vfq|truefrench|fre|fra)(?![a-zA-Z0-9])", re.IGNORECASE)),
    ("Italian", re.compile(r"(?<![a-zA-Z0-9])(italian|ita)(?![a-zA-Z0-9])", re.IGNORECASE)),
    ("German", re.compile(r"(?<![a-zA-Z0-9])(german|ger|deu)(?![a-zA-Z0-9])", re.IGNORECASE)),
    ("Portuguese", re.compile(r"(?<![a-zA-Z0-9])(portuguese|por|pt-br)(?![a-zA-Z0-9])", re.IGNORECASE)),
    ("Japanese", re.compile(r"(?<![a-zA-Z0-9])(japanese|jpn|jap)(?![a-zA-Z0-9])", re.IGNORECASE)),
    ("Korean", re.compile(r"(?<![a-zA-Z0-9])(korean|kor)(?![a-zA-Z0-9])", re.IGNORECASE)),
]

RESOLUTION_RE = re.compile(r"(2160p|4k|1080p|720p|576p|480p)", re.IGNORECASE)
SOURCE_RE = re.compile(
    r"(remux|bluray|blu-ray|bdrip|web-dl|webdl|webrip|hdtv|dvdrip|cam)",
    re.IGNORECASE,
)
TIMELEFT_RE = re.compile(r"^(?:(\d+)\.)?(\d{1,2}):(\d{2}):(\d{2})(?:\.\d+)?$")

QBIT_SEEDING_STATES = {
    "uploading",
    "forcedup",
    "stalledup",
    "pausedup",
    "stoppedup",
    "queuedup",
    "checkingup",
}

STATE_PRIORITY: dict[DownloadState, int] = {
    "error": 0,
    "warning": 1,
    "downloading": 2,
    "importing": 3,
    "stalled": 4,
    "queued": 5,
    "paused": 6,
    "unknown": 7,
    "seeding": 8,
}


def format_bytes(num_bytes: int) -> str:
    """Convierte bytes a representación legible (KB, MB, GB, TB)."""
    size = float(max(0, num_bytes))
    units = ["B", "KB", "MB", "GB", "TB"]
    for unit in units:
        if size < 1024.0 or unit == units[-1]:
            if unit == "B":
                return f"{int(size)} B"
            if unit in ("KB", "MB") and size >= 100:
                return f"{size:.0f} {unit}"
            return f"{size:.1f} {unit}"
        size /= 1024.0
    return "0 B"


def format_speed(bps: int) -> str:
    """Convierte velocidad en bytes/segundo a formato legible (KB/s o MB/s)."""
    if bps <= 0:
        return "0 B/s"
    return f"{format_bytes(bps)}/s"


def format_eta(seconds: Optional[int], *, idle_symbol: str = "—") -> str:
    """Formatea un ETA en segundos a texto corto tipo `12m 30s` o `1h 05m`."""
    if seconds is None or seconds < 0:
        return idle_symbol
    # qBittorrent devuelve 8640000 (100 días) cuando el ETA es infinito
    if seconds >= 8640000:
        return "∞"
    if seconds == 0:
        return "0s"

    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)

    if days > 0:
        return f"{days}d {hours:02d}h"
    if hours > 0:
        return f"{hours}h {minutes:02d}m"
    if minutes > 0:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def parse_arr_timeleft(timeleft: Optional[str]) -> Optional[int]:
    """Convierte `timeleft` de Radarr/Sonarr (ej. `00:14:22` o `1.02:10:00`) a segundos."""
    if not timeleft or not isinstance(timeleft, str):
        return None
    match = TIMELEFT_RE.match(timeleft.strip())
    if not match:
        return None
    days = int(match.group(1) or 0)
    hours = int(match.group(2))
    minutes = int(match.group(3))
    seconds = int(match.group(4))
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def extract_languages(arr_item: dict[str, Any], release_name: str = "") -> list[str]:
    """Extrae idiomas de Radarr/Sonarr con fallback mediante análisis del release."""
    raw_langs = arr_item.get("languages")
    extracted: list[str] = []
    if isinstance(raw_langs, list):
        for lang in raw_langs:
            if isinstance(lang, dict):
                name = str(lang.get("name") or "").strip()
            else:
                name = str(lang or "").strip()
            if name and name.lower() not in ("unknown", "original") and name not in extracted:
                extracted.append(name)

    if extracted:
        return extracted

    if release_name:
        for label, pattern in LANGUAGE_PATTERNS:
            if pattern.search(release_name) and label not in extracted:
                extracted.append(label)

    return extracted


def extract_quality(arr_item: Optional[dict[str, Any]], release_name: str = "") -> str:
    """Obtiene la calidad exacta desde Radarr/Sonarr o la infiere del nombre del torrent."""
    if arr_item:
        quality_obj = arr_item.get("quality") or {}
        if isinstance(quality_obj, dict):
            inner = quality_obj.get("quality") or {}
            if isinstance(inner, dict) and inner.get("name"):
                name = str(inner["name"]).strip()
                if name and name.lower() != "unknown":
                    return name

    if release_name:
        src_match = SOURCE_RE.search(release_name)
        res_match = RESOLUTION_RE.search(release_name)
        parts: list[str] = []
        if src_match:
            src_raw = src_match.group(1).lower()
            src_map = {
                "bluray": "Bluray",
                "blu-ray": "Bluray",
                "web-dl": "WEB-DL",
                "webdl": "WEB-DL",
                "webrip": "WEBRip",
                "hdtv": "HDTV",
                "remux": "Remux",
                "bdrip": "BDRip",
                "dvdrip": "DVDRip",
                "cam": "CAM",
            }
            parts.append(src_map.get(src_raw, src_match.group(1)))
        if res_match:
            res = res_match.group(1).lower()
            parts.append("2160p" if res == "4k" else res)
        if parts:
            return "-".join(parts)

    return "Desconocida"


def extract_alerts(arr_item: dict[str, Any]) -> tuple[bool, Optional[Literal["warning", "error"]], list[str]]:
    """Extrae alertas y mensajes detallados reportados por Radarr/Sonarr."""
    tracked_status = str(arr_item.get("trackedDownloadStatus") or "").strip().lower()
    raw_messages = arr_item.get("statusMessages") or []
    error_message = str(arr_item.get("errorMessage") or "").strip()

    messages: list[str] = []
    if error_message:
        messages.append(error_message)

    if isinstance(raw_messages, list):
        for entry in raw_messages:
            if not isinstance(entry, dict):
                continue
            title = str(entry.get("title") or "").strip()
            sub_msgs = entry.get("messages") or []
            added_sub = False
            if isinstance(sub_msgs, list):
                for msg in sub_msgs:
                    cleaned = str(msg or "").strip()
                    if cleaned and cleaned not in messages:
                        messages.append(cleaned)
                        added_sub = True
            if title and not added_sub and title not in messages:
                messages.append(title)

    if tracked_status in ("warning", "error"):
        level: Literal["warning", "error"] = "error" if tracked_status == "error" else "warning"
        if not messages:
            messages.append("Radarr/Sonarr reporta una incidencia en esta descarga.")
        return (True, level, messages)

    if messages:
        return (True, "warning", messages)

    return (False, None, [])


def resolve_state(
    arr_item: Optional[dict[str, Any]],
    torrent: Optional[dict[str, Any]],
    alert_level: Optional[Literal["warning", "error"]],
) -> tuple[DownloadState, str]:
    """Determina el estado unificado y su etiqueta legible en español."""
    tracked_state = (
        str(arr_item.get("trackedDownloadState") or "").strip().lower()
        if arr_item
        else ""
    )
    arr_status = str(arr_item.get("status") or "").strip().lower() if arr_item else ""

    if alert_level == "error" or arr_status == "failed":
        return ("error", "Error")

    if tracked_state in ("importing", "importpending", "importblocked"):
        if alert_level == "warning":
            return ("warning", "Aviso al importar")
        return ("importing", "Importando")

    if torrent:
        q_state = str(torrent.get("state") or "").strip().lower()
        if q_state in ("downloading", "forceddl", "metadl", "allocating"):
            return ("downloading", "Descargando")
        if q_state in ("pauseddl", "stoppeddl"):
            return ("paused", "Pausado")
        if q_state == "stalleddl":
            return ("stalled", "Sin fuentes")
        if q_state in ("queueddl", "checkingdl", "checkingresumedata", "moving"):
            return ("queued", "En cola")
        if q_state in ("error", "missingfiles"):
            return ("error", "Error")
        if q_state in QBIT_SEEDING_STATES:
            if arr_item:
                if alert_level == "warning":
                    return ("warning", "Aviso al importar")
                return ("importing", "Importando")
            return ("seeding", "Completado")

    if arr_status == "downloading":
        return ("downloading", "Descargando")
    if arr_status == "paused":
        return ("paused", "Pausado")
    if arr_status in ("queued", "delay"):
        return ("queued", "En cola")
    if arr_status == "completed":
        return ("warning", "Aviso al importar") if alert_level == "warning" else ("importing", "Importando")
    if arr_status == "warning" or alert_level == "warning":
        return ("warning", "Aviso")

    return ("unknown", "En proceso")


def _can_force_import(
    arr_item: Optional[dict[str, Any]],
    state: DownloadState,
    progress: float,
    has_alert: bool,
    download_hash: Optional[str],
) -> bool:
    """Indica si una descarga en Radarr/Sonarr puede desatascarse con ManualImport."""
    if not download_hash or not arr_item:
        return False
    if not (has_alert or state in ("warning", "error", "importing")):
        return False
    tracked_state = str(arr_item.get("trackedDownloadState") or "").strip().lower()
    arr_status = str(arr_item.get("status") or "").strip().lower()
    return (
        progress >= 99.0
        or tracked_state in ("importpending", "importblocked", "importing")
        or arr_status == "completed"
    )


def _is_sample_candidate(candidate: dict[str, Any]) -> bool:
    """Detecta si Radarr/Sonarr marcó un archivo candidato como sample."""
    for rej in candidate.get("rejections") or []:
        if isinstance(rej, dict):
            reason = str(rej.get("reason") or rej.get("message") or "").lower()
        else:
            reason = str(rej or "").lower()
        if "sample" in reason:
            return True
    name = str(candidate.get("relativePath") or candidate.get("path") or "").lower()
    return "/sample" in name or "\\sample" in name


async def execute_manual_import_for_records(
    client: ArrClient,
    source: Literal["radarr", "sonarr"],
    records: list[dict[str, Any]],
) -> tuple[int, Optional[int]]:
    """Prepara los archivos candidatos de /api/v3/manualimport y lanza ManualImport en *arr."""
    by_download_id: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        if not isinstance(rec, dict):
            continue
        raw_dl_id = str(rec.get("downloadId") or "").strip()
        if raw_dl_id:
            by_download_id.setdefault(raw_dl_id, []).append(rec)

    if not by_download_id:
        raise ValueError(
            "Esta descarga no tiene un identificador downloadId válido para importar manualmente."
        )

    import_files: list[dict[str, Any]] = []
    for raw_dl_id, dl_records in by_download_id.items():
        candidates = await client.get_manual_import_files(
            download_id=raw_dl_id,
            filter_existing_files=True,
        )
        if not candidates:
            candidates = await client.get_manual_import_files(
                download_id=raw_dl_id,
                filter_existing_files=False,
            )

        if len(candidates) > 1:
            non_sample = [c for c in candidates if not _is_sample_candidate(c)]
            if non_sample:
                candidates = non_sample

        primary_rec = dl_records[0]
        for cand in candidates:
            file_path = str(cand.get("path") or "").strip()
            if not file_path:
                continue

            entry: dict[str, Any] = {
                "path": file_path,
                "downloadId": raw_dl_id,
                "indexerFlags": int(cand.get("indexerFlags") or 0),
            }

            quality = cand.get("quality") or primary_rec.get("quality")
            if isinstance(quality, dict):
                entry["quality"] = quality

            languages = cand.get("languages")
            if not isinstance(languages, list) or not languages:
                languages = primary_rec.get("languages")
            entry["languages"] = languages if isinstance(languages, list) else []

            folder_name = str(cand.get("folderName") or "").strip()
            if folder_name:
                entry["folderName"] = folder_name
            release_group = str(cand.get("releaseGroup") or "").strip()
            if release_group:
                entry["releaseGroup"] = release_group

            if source == "radarr":
                cand_movie = cand.get("movie") or {}
                movie_id = cand_movie.get("id") if isinstance(cand_movie, dict) else None
                if not isinstance(movie_id, int) or movie_id <= 0:
                    movie_id = next(
                        (
                            int(r["movieId"])
                            for r in dl_records
                            if isinstance(r.get("movieId"), int) and r["movieId"] > 0
                        ),
                        None,
                    )
                if not isinstance(movie_id, int) or movie_id <= 0:
                    continue
                entry["movieId"] = movie_id
            else:
                cand_series = cand.get("series") or {}
                series_id = cand_series.get("id") if isinstance(cand_series, dict) else None
                if not isinstance(series_id, int) or series_id <= 0:
                    series_id = next(
                        (
                            int(r["seriesId"])
                            for r in dl_records
                            if isinstance(r.get("seriesId"), int) and r["seriesId"] > 0
                        ),
                        None,
                    )

                episode_ids = [
                    int(ep["id"])
                    for ep in (cand.get("episodes") or [])
                    if isinstance(ep, dict) and isinstance(ep.get("id"), int) and ep["id"] > 0
                ]
                if not episode_ids:
                    episode_ids = [
                        int(r["episodeId"])
                        for r in dl_records
                        if isinstance(r.get("episodeId"), int) and r["episodeId"] > 0
                    ]
                if not isinstance(series_id, int) or series_id <= 0 or not episode_ids:
                    continue
                entry["seriesId"] = series_id
                entry["episodeIds"] = episode_ids
                if cand.get("releaseType"):
                    entry["releaseType"] = cand["releaseType"]

            import_files.append(entry)

    if not import_files:
        raise ValueError(
            "No se encontraron archivos listos para importar en el servidor. Comprueba la cola en Radarr/Sonarr."
        )

    cmd = await client.trigger_manual_import(import_files, import_mode="auto")
    cmd_id = cmd.get("id") if isinstance(cmd, dict) and isinstance(cmd.get("id"), int) else None
    return (len(import_files), cmd_id)


class DownloadsService:
    """Cruza Radarr, Sonarr y qBittorrent en paralelo y gestiona cancelaciones."""

    def __init__(
        self,
        radarr_client: ArrClient,
        sonarr_client: ArrClient,
        qbit_client: QBittorrentClient,
        seerr_client: Optional[SeerrClient] = None,
        include_orphan_seeding: bool = False,
    ) -> None:
        self.radarr = radarr_client
        self.sonarr = sonarr_client
        self.qbit = qbit_client
        self.seerr = seerr_client
        self.default_include_seeding = include_orphan_seeding

    async def _fetch_source(
        self,
        service: DownloadSource,
        coro: Any,
        is_configured: bool,
    ) -> tuple[list[dict[str, Any]], ServiceStatusNote]:
        if not is_configured:
            return (
                [],
                ServiceStatusNote(
                    service=service,
                    ok=False,
                    configured=False,
                    error=f"{service.capitalize()} no está configurado.",
                ),
            )
        try:
            data = await coro
            return (data, ServiceStatusNote(service=service, ok=True, configured=True))
        except ServiceNotConfiguredError as exc:
            return (
                [],
                ServiceStatusNote(
                    service=service,
                    ok=False,
                    configured=False,
                    error=exc.message,
                ),
            )
        except ServiceClientError as exc:
            return (
                [],
                ServiceStatusNote(
                    service=service,
                    ok=False,
                    configured=True,
                    error=exc.message,
                ),
            )
        except Exception as exc:  # noqa: BLE001
            return (
                [],
                ServiceStatusNote(
                    service=service,
                    ok=False,
                    configured=True,
                    error=f"Error inesperado consultando {service}: {exc}",
                ),
            )

    def _index_torrents(self, torrents: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        index: dict[str, dict[str, Any]] = {}
        for torrent in torrents:
            if not isinstance(torrent, dict):
                continue
            for key in ("hash", "infohash_v1", "infohash_v2"):
                raw_hash = torrent.get(key)
                if isinstance(raw_hash, str) and raw_hash.strip():
                    index[raw_hash.strip().lower()] = torrent
        return index

    def _build_metrics(
        self,
        arr_item: Optional[dict[str, Any]],
        torrent: Optional[dict[str, Any]],
        state: DownloadState,
    ) -> tuple[float, int, int, int, Optional[int]]:
        """Devuelve (progress_pct, speed_bps, downloaded_bytes, total_bytes, eta_seconds)."""
        if torrent:
            raw_progress = torrent.get("progress")
            progress = round(max(0.0, min(100.0, float(raw_progress or 0.0) * 100.0)), 1)
            speed_bps = max(0, int(torrent.get("dlspeed") or 0))
            total_bytes = max(
                0,
                int(torrent.get("size") or torrent.get("total_size") or 0),
            )
            completed = torrent.get("completed")
            if completed is None:
                completed = torrent.get("downloaded")
            if completed is None and total_bytes > 0:
                completed = int(total_bytes * (progress / 100.0))
            downloaded_bytes = max(0, min(total_bytes, int(completed or 0))) if total_bytes > 0 else max(0, int(completed or 0))
            eta_raw = torrent.get("eta")
            eta_seconds = int(eta_raw) if isinstance(eta_raw, (int, float)) else None
            if state in ("seeding", "importing") and progress >= 99.9:
                eta_seconds = 0
            return (progress, speed_bps, downloaded_bytes, total_bytes, eta_seconds)

        if arr_item:
            total_bytes = max(0, int(float(arr_item.get("size") or 0)))
            size_left = max(0, int(float(arr_item.get("sizeleft") or 0)))
            downloaded_bytes = max(0, total_bytes - size_left)
            progress = (
                round(max(0.0, min(100.0, (downloaded_bytes / total_bytes) * 100.0)), 1)
                if total_bytes > 0
                else 0.0
            )
            eta_seconds = parse_arr_timeleft(arr_item.get("timeleft"))
            return (progress, 0, downloaded_bytes, total_bytes, eta_seconds)

        return (0.0, 0, 0, 0, None)

    def _build_radarr_item(
        self,
        record: dict[str, Any],
        torrent: Optional[dict[str, Any]],
    ) -> DownloadItem:
        movie = record.get("movie") or {}
        movie_title = str(movie.get("title") or "").strip()
        movie_year = movie.get("year")
        release_name = str(record.get("title") or (torrent.get("name") if torrent else "") or "").strip()

        if movie_title:
            title = f"{movie_title} ({movie_year})" if movie_year else movie_title
        else:
            title = release_name or f"Película #{record.get('id')}"

        download_hash = str(record.get("downloadId") or "").strip().lower() or None
        has_alert, alert_level, alert_messages = extract_alerts(record)
        state, state_label = resolve_state(record, torrent, alert_level)
        progress, speed_bps, downloaded_bytes, total_bytes, eta_seconds = self._build_metrics(
            record, torrent, state
        )

        idle_symbol = "—" if state in ("paused", "queued", "importing", "seeding") else "∞"

        return DownloadItem(
            id=str(record["id"]),
            source="radarr",
            media_type="movie",
            title=title,
            subtitle=release_name if release_name and release_name != title else None,
            release_name=release_name or None,
            torrent_hash=download_hash,
            state=state,
            state_label=state_label,
            quality=extract_quality(record, release_name),
            languages=extract_languages(record, release_name),
            progress=progress,
            download_speed_bps=speed_bps,
            download_speed_human=format_speed(speed_bps),
            downloaded_bytes=downloaded_bytes,
            total_bytes=total_bytes,
            size_human=f"{format_bytes(downloaded_bytes)} / {format_bytes(total_bytes)}",
            eta_seconds=eta_seconds,
            eta_human=format_eta(eta_seconds, idle_symbol=idle_symbol),
            has_alert=has_alert,
            alert_level=alert_level,
            alert_messages=alert_messages,
            can_blocklist=True,
            can_force_import=_can_force_import(record, state, progress, has_alert, download_hash),
            episode_count=1,
        )

    def _build_sonarr_items(
        self,
        records: list[dict[str, Any]],
        torrent_index: dict[str, dict[str, Any]],
        matched_hashes: set[str],
    ) -> list[DownloadItem]:
        """Agrupa registros de Sonarr por downloadId (packs de temporada) y los enriquece."""
        grouped: dict[str, list[dict[str, Any]]] = {}
        for idx, rec in enumerate(records):
            if not isinstance(rec, dict):
                continue
            dl_id = str(rec.get("downloadId") or "").strip().lower()
            group_key = f"hash:{dl_id}" if dl_id else f"single:{rec.get('id', idx)}"
            grouped.setdefault(group_key, []).append(rec)

        items: list[DownloadItem] = []
        for group_records in grouped.values():
            primary = group_records[0]
            dl_hash = str(primary.get("downloadId") or "").strip().lower() or None
            torrent = torrent_index.get(dl_hash) if dl_hash else None
            if dl_hash and torrent:
                matched_hashes.add(dl_hash)
                if torrent.get("hash"):
                    matched_hashes.add(str(torrent["hash"]).strip().lower())

            series = primary.get("series") or {}
            raw_series_id = primary.get("seriesId")
            if not isinstance(raw_series_id, int):
                raw_series_id = series.get("id") if isinstance(series.get("id"), int) else None
            series_id: Optional[int] = raw_series_id if isinstance(raw_series_id, int) and raw_series_id > 0 else None
            series_title = str(series.get("title") or "").strip()
            release_name = str(primary.get("title") or (torrent.get("name") if torrent else "") or "").strip()

            # Extraer temporada(s) y episodio(s) del grupo
            ep_coords: list[tuple[int, int, str]] = []
            for rec in group_records:
                ep = rec.get("episode") or {}
                s_num = ep.get("seasonNumber")
                e_num = ep.get("episodeNumber")
                ep_title = str(ep.get("title") or "").strip()
                if isinstance(s_num, int) and isinstance(e_num, int):
                    ep_coords.append((s_num, e_num, ep_title))

            ep_coords.sort(key=lambda t: (t[0], t[1]))
            subtitle: Optional[str] = None
            season_number: Optional[int] = None
            episode_number: Optional[int] = None
            episode_code: Optional[str] = None

            if len(ep_coords) == 1:
                s_num, e_num, ep_title = ep_coords[0]
                season_number = s_num
                episode_number = e_num
                code = f"S{s_num:02d}E{e_num:02d}"
                episode_code = code
                title = f"{series_title} - {code}" if series_title else f"{code} · {release_name}"
                subtitle = ep_title or (release_name if release_name != title else None)
            elif len(ep_coords) > 1:
                seasons_set = sorted({s for s, _, _ in ep_coords})
                season_number = seasons_set[0]
                episode_number = ep_coords[0][1]
                if len(seasons_set) == 1:
                    s_num = seasons_set[0]
                    min_e = ep_coords[0][1]
                    max_e = ep_coords[-1][1]
                    episode_code = f"S{s_num:02d} E{min_e:02d}–E{max_e:02d}"
                    title = (
                        f"{series_title} - S{s_num:02d} (E{min_e:02d}–E{max_e:02d})"
                        if series_title
                        else f"S{s_num:02d} (E{min_e:02d}–E{max_e:02d})"
                    )
                else:
                    episode_code = f"Pack ({len(ep_coords)} eps)"
                    title = (
                        f"{series_title} - Pack ({len(ep_coords)} eps)"
                        if series_title
                        else release_name
                    )
                subtitle = f"Pack de {len(ep_coords)} episodios"
            else:
                title = series_title or release_name or f"Serie #{primary.get('id')}"
                subtitle = release_name if release_name and release_name != title else None

            # Combinar alertas de todos los registros del pack sin duplicados
            has_alert = False
            alert_level: Optional[Literal["warning", "error"]] = None
            alert_messages: list[str] = []
            for rec in group_records:
                rec_has, rec_level, rec_msgs = extract_alerts(rec)
                if rec_has:
                    has_alert = True
                    if rec_level == "error" or alert_level is None:
                        alert_level = rec_level
                    for msg in rec_msgs:
                        if msg not in alert_messages:
                            alert_messages.append(msg)

            state, state_label = resolve_state(primary, torrent, alert_level)
            progress, speed_bps, downloaded_bytes, total_bytes, eta_seconds = self._build_metrics(
                primary, torrent, state
            )

            queue_ids = [str(rec["id"]) for rec in group_records if rec.get("id") is not None]
            idle_symbol = "—" if state in ("paused", "queued", "importing", "seeding") else "∞"

            items.append(
                DownloadItem(
                    id=",".join(queue_ids),
                    source="sonarr",
                    media_type="tv",
                    title=title,
                    subtitle=subtitle,
                    release_name=release_name or None,
                    torrent_hash=dl_hash,
                    state=state,
                    state_label=state_label,
                    quality=extract_quality(primary, release_name),
                    languages=extract_languages(primary, release_name),
                    progress=progress,
                    download_speed_bps=speed_bps,
                    download_speed_human=format_speed(speed_bps),
                    downloaded_bytes=downloaded_bytes,
                    total_bytes=total_bytes,
                    size_human=f"{format_bytes(downloaded_bytes)} / {format_bytes(total_bytes)}",
                    eta_seconds=eta_seconds,
                    eta_human=format_eta(eta_seconds, idle_symbol=idle_symbol),
                    has_alert=has_alert,
                    alert_level=alert_level,
                    alert_messages=alert_messages,
                    can_blocklist=True,
                    can_force_import=_can_force_import(primary, state, progress, has_alert, dl_hash),
                    episode_count=max(1, len(ep_coords) or len(group_records)),
                    series_id=series_id,
                    series_title=series_title or None,
                    season_number=season_number,
                    episode_number=episode_number,
                    episode_code=episode_code,
                )
            )

        return items

    def _build_orphan_qbit_item(self, torrent: dict[str, Any]) -> DownloadItem:
        raw_hash = str(torrent.get("hash") or "").strip().lower()
        name = str(torrent.get("name") or raw_hash or "Torrent").strip()
        category = str(torrent.get("category") or "").strip().lower()

        media_type: Literal["movie", "tv", "other"] = "other"
        if any(tag in category for tag in ("radarr", "movie", "peli")):
            media_type = "movie"
        elif any(tag in category for tag in ("sonarr", "tv", "serie")):
            media_type = "tv"

        state, state_label = resolve_state(None, torrent, None)
        progress, speed_bps, downloaded_bytes, total_bytes, eta_seconds = self._build_metrics(
            None, torrent, state
        )

        has_alert = state == "error"
        alert_level: Optional[Literal["warning", "error"]] = "error" if has_alert else None
        alert_messages = (
            ["qBittorrent reporta un error en este torrent (archivos faltantes o fallo de disco)."]
            if has_alert
            else []
        )
        idle_symbol = "—" if state in ("paused", "queued", "seeding") else "∞"

        return DownloadItem(
            id=raw_hash,
            source="qbittorrent",
            media_type=media_type,
            title=name,
            subtitle=f"Categoría: {torrent.get('category')}" if torrent.get("category") else "Solo en qBittorrent",
            release_name=name,
            torrent_hash=raw_hash,
            state=state,
            state_label=state_label,
            quality=extract_quality(None, name),
            languages=extract_languages({}, name),
            progress=progress,
            download_speed_bps=speed_bps,
            download_speed_human=format_speed(speed_bps),
            downloaded_bytes=downloaded_bytes,
            total_bytes=total_bytes,
            size_human=f"{format_bytes(downloaded_bytes)} / {format_bytes(total_bytes)}",
            eta_seconds=eta_seconds,
            eta_human=format_eta(eta_seconds, idle_symbol=idle_symbol),
            has_alert=has_alert,
            alert_level=alert_level,
            alert_messages=alert_messages,
            can_blocklist=False,
            episode_count=1,
        )

    async def get_downloads(
        self,
        *,
        include_seeding: Optional[bool] = None,
    ) -> DownloadsResponse:
        """Obtiene y cruza las descargas activas de Radarr, Sonarr y qBittorrent."""
        show_seeding = (
            self.default_include_seeding if include_seeding is None else include_seeding
        )

        (radarr_queue, radarr_status), (sonarr_queue, sonarr_status), (qbit_torrents, qbit_status) = (
            await asyncio.gather(
                self._fetch_source("radarr", self.radarr.get_queue(), self.radarr.is_configured),
                self._fetch_source("sonarr", self.sonarr.get_queue(), self.sonarr.is_configured),
                self._fetch_source("qbittorrent", self.qbit.get_torrents(), self.qbit.is_configured),
            )
        )

        torrent_index = self._index_torrents(qbit_torrents)
        matched_hashes: set[str] = set()
        items: list[DownloadItem] = []

        # 1. Procesar cola de Radarr
        for record in radarr_queue:
            if not isinstance(record, dict) or record.get("id") is None:
                continue
            dl_hash = str(record.get("downloadId") or "").strip().lower()
            torrent = torrent_index.get(dl_hash) if dl_hash else None
            if dl_hash and torrent:
                matched_hashes.add(dl_hash)
                if torrent.get("hash"):
                    matched_hashes.add(str(torrent["hash"]).strip().lower())
            items.append(self._build_radarr_item(record, torrent))

        # 2. Procesar cola de Sonarr (agrupando packs por hash)
        items.extend(self._build_sonarr_items(sonarr_queue, torrent_index, matched_hashes))

        # 3. Incorporar torrents huérfanos de qBittorrent no presentes en Radarr/Sonarr
        for torrent in qbit_torrents:
            if not isinstance(torrent, dict):
                continue
            t_hash = str(torrent.get("hash") or "").strip().lower()
            if not t_hash or t_hash in matched_hashes:
                continue
            # También comprobar infohash_v1 / infohash_v2
            alt_hashes = {
                str(torrent.get(k) or "").strip().lower()
                for k in ("infohash_v1", "infohash_v2")
                if torrent.get(k)
            }
            if alt_hashes & matched_hashes:
                continue

            q_state = str(torrent.get("state") or "").strip().lower()
            if not show_seeding and q_state in QBIT_SEEDING_STATES:
                continue

            items.append(self._build_orphan_qbit_item(torrent))

        # Ordenar: errores/avisos y descargas activas primero, luego velocidad y progreso
        items.sort(
            key=lambda item: (
                STATE_PRIORITY.get(item.state, 99),
                -item.download_speed_bps,
                -item.progress,
                item.title.lower(),
            )
        )

        active_items = [item for item in items if item.state != "seeding"]
        total_speed = sum(item.download_speed_bps for item in items)
        warnings_count = sum(1 for item in items if item.has_alert)

        summary = DownloadsSummary(
            active_count=len(active_items),
            total_count=len(items),
            total_speed_bps=total_speed,
            total_speed_human=format_speed(total_speed),
            warnings_count=warnings_count,
        )

        return DownloadsResponse(
            items=items,
            summary=summary,
            services=[radarr_status, sonarr_status, qbit_status],
            updated_at=datetime.now(timezone.utc).isoformat(),
        )

    async def delete_download(
        self,
        *,
        source: DownloadSource,
        item_id: str,
        remove_from_client: bool = True,
        blocklist: bool = False,
        delete_media: bool = False,
    ) -> DeleteDownloadResponse:
        """Cancela/elimina una descarga en Radarr, Sonarr o qBittorrent (y opcionalmente borra la serie/película completa)."""
        cleaned_id = item_id.strip()
        if not cleaned_id:
            raise ValueError("El identificador de la descarga no puede estar vacío.")

        if source in ("radarr", "sonarr"):
            try:
                queue_ids = [int(part.strip()) for part in cleaned_id.split(",") if part.strip()]
            except ValueError as exc:
                raise ValueError(
                    f"El identificador '{cleaned_id}' no es un ID de cola numérico válido para {source}."
                ) from exc

            if not queue_ids:
                raise ValueError("No se especificó ningún ID de cola válido.")

            client = self.radarr if source == "radarr" else self.sonarr
            effective_remove_client = True if delete_media else remove_from_client

            arr_media_id: Optional[int] = None
            tmdb_id: Optional[int] = None
            titles: list[str] = []
            release_names: list[str] = []
            year: Optional[str] = None
            hashes_to_clean: set[str] = set()
            all_queue_ids = list(queue_ids)

            # Inspeccionar la cola antes de borrar para poder limpiar primero qBittorrent y/o la serie completa
            if delete_media or effective_remove_client:
                try:
                    current_queue = await client.get_queue()
                    target_set = set(queue_ids)
                    for rec in current_queue:
                        if not isinstance(rec, dict) or rec.get("id") not in target_set:
                            continue
                        dl_hash = str(rec.get("downloadId") or "").strip().lower()
                        if dl_hash:
                            hashes_to_clean.add(dl_hash)
                        rec_title = str(rec.get("title") or "").strip()
                        if rec_title and rec_title not in release_names:
                            release_names.append(rec_title)
                        if source == "radarr":
                            if isinstance(rec.get("movieId"), int):
                                arr_media_id = int(rec["movieId"])
                            movie_obj = rec.get("movie") or {}
                            if isinstance(movie_obj.get("tmdbId"), int):
                                tmdb_id = int(movie_obj["tmdbId"])
                            if isinstance(movie_obj.get("title"), str) and movie_obj["title"].strip():
                                titles.append(movie_obj["title"].strip())
                            if isinstance(movie_obj.get("year"), int):
                                year = str(movie_obj["year"])
                        else:
                            if isinstance(rec.get("seriesId"), int):
                                arr_media_id = int(rec["seriesId"])
                            series_obj = rec.get("series") or {}
                            if isinstance(series_obj.get("tmdbId"), int):
                                tmdb_id = int(series_obj["tmdbId"])
                            if isinstance(series_obj.get("title"), str) and series_obj["title"].strip():
                                titles.append(series_obj["title"].strip())

                    # Si se va a borrar la película/serie completa, incluir todas sus descargas activas + historial completo
                    if delete_media and arr_media_id is not None:
                        id_key = "movieId" if source == "radarr" else "seriesId"
                        for rec in current_queue:
                            if isinstance(rec, dict) and rec.get(id_key) == arr_media_id and isinstance(rec.get("id"), int):
                                qid = int(rec["id"])
                                if qid not in all_queue_ids:
                                    all_queue_ids.append(qid)
                                dl_hash = str(rec.get("downloadId") or "").strip().lower()
                                if dl_hash:
                                    hashes_to_clean.add(dl_hash)
                                rec_title = str(rec.get("title") or "").strip()
                                if rec_title and rec_title not in release_names:
                                    release_names.append(rec_title)

                        try:
                            history = (
                                await self.radarr.get_movie_history(arr_media_id)
                                if source == "radarr"
                                else await self.sonarr.get_series_history(arr_media_id)
                            )
                            hashes_to_clean.update(collect_hashes_from_records(history))
                        except ServiceClientError:
                            pass
                except ServiceClientError:
                    pass

            # PRIMERO purgar en qBittorrent (stop + deleteFiles=true) antes de que Radarr/Sonarr toque el torrent
            removed_torrents = 0
            if effective_remove_client and self.qbit.is_configured:
                removed_torrents = await purge_torrents_from_qbit(
                    self.qbit,
                    known_hashes=hashes_to_clean,
                    media_type="movie" if source == "radarr" else "tv",
                    titles=titles if delete_media else [],
                    exact_names=release_names,
                    year=year,
                    delete_files=True,
                )

            # DESPUÉS eliminar de la cola de Radarr/Sonarr
            await client.delete_queue_items(
                all_queue_ids,
                remove_from_client=effective_remove_client,
                blocklist=blocklist,
            )

            actions: list[str] = ["eliminada de la cola"]
            if effective_remove_client:
                if removed_torrents > 0:
                    actions.append(f"{removed_torrents} torrent(s) borrados en qBittorrent")
                else:
                    actions.append("archivos borrados en qBittorrent")
            if blocklist:
                actions.append("añadida a blocklist")

            # Si el usuario pidió borrar la película/serie por completo del servidor
            if delete_media and arr_media_id is not None:
                try:
                    if source == "radarr":
                        await self.radarr.delete_movie(arr_media_id, delete_files=True)
                        actions.append("película borrada de Radarr y disco")
                    else:
                        await self.sonarr.delete_series(arr_media_id, delete_files=True)
                        actions.append("serie borrada de Sonarr y disco")
                except ServiceNotFoundError:
                    pass

                # Limpiar también el estado en Seerr para que vuelva a "No disponible"
                if self.seerr and self.seerr.is_configured and tmdb_id:
                    try:
                        seerr_raw = (
                            await self.seerr.get_movie(tmdb_id)
                            if source == "radarr"
                            else await self.seerr.get_tv(tmdb_id)
                        )
                        media_info = seerr_raw.get("mediaInfo") or {}
                        seerr_media_id = media_info.get("id")
                        for req in media_info.get("requests") or []:
                            if isinstance(req, dict) and isinstance(req.get("id"), int):
                                try:
                                    await self.seerr.delete_request(int(req["id"]))
                                except ServiceClientError:
                                    pass
                        if isinstance(seerr_media_id, int) and seerr_media_id > 0:
                            await self.seerr.delete_media(seerr_media_id)
                            actions.append("limpiada en Seerr")
                    except ServiceClientError:
                        pass

            return DeleteDownloadResponse(
                success=True,
                source=source,
                id=cleaned_id,
                remove_from_client=effective_remove_client,
                blocklist=blocklist,
                delete_media=delete_media,
                removed_torrents=removed_torrents,
                message=f"Descarga en {source.capitalize()} {', '.join(actions)}.",
            )

        # Torrent huérfano en qBittorrent
        if remove_from_client:
            try:
                await self.qbit.stop_torrents(cleaned_id)
            except ServiceClientError:
                pass
        await self.qbit.delete_torrents(
            cleaned_id,
            delete_files=remove_from_client,
        )
        suffix = " y archivos eliminados del disco" if remove_from_client else " manteniendo archivos en disco"
        return DeleteDownloadResponse(
            success=True,
            source="qbittorrent",
            id=cleaned_id,
            remove_from_client=remove_from_client,
            blocklist=False,
            delete_media=False,
            message=f"Torrent eliminado de qBittorrent{suffix}.",
        )

    async def force_import(
        self,
        *,
        source: DownloadSource,
        item_id: str,
    ) -> ForceImportResponse:
        """Fuerza la importación manual de una descarga atascada en Radarr o Sonarr."""
        if source not in ("radarr", "sonarr"):
            raise ValueError(
                "Solo se puede forzar la importación de descargas gestionadas por Radarr o Sonarr."
            )

        cleaned_id = item_id.strip()
        if not cleaned_id:
            raise ValueError("El identificador de la descarga no puede estar vacío.")

        try:
            queue_ids = [int(part.strip()) for part in cleaned_id.split(",") if part.strip()]
        except ValueError as exc:
            raise ValueError(
                f"El identificador '{cleaned_id}' no es un ID de cola numérico válido para {source}."
            ) from exc

        if not queue_ids:
            raise ValueError("No se especificó ningún ID de cola válido.")

        client = self.radarr if source == "radarr" else self.sonarr
        current_queue = await client.get_queue()
        target_set = set(queue_ids)
        matching_records = [
            rec
            for rec in current_queue
            if isinstance(rec, dict) and rec.get("id") in target_set
        ]
        if not matching_records:
            raise ServiceNotFoundError(
                source,
                f"No se encontró la descarga en la cola activa de {source.capitalize()}.",
            )

        imported_count, cmd_id = await execute_manual_import_for_records(
            client, source, matching_records
        )
        return ForceImportResponse(
            success=True,
            source=source,
            id=cleaned_id,
            imported_files=imported_count,
            command_id=cmd_id,
            message=f"Importación forzada enviada a {source.capitalize()} ({imported_count} archivo(s)). En unos segundos aparecerá disponible.",
        )

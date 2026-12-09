"""Utilidades compartidas para localizar y eliminar por completo torrents en qBittorrent."""

import re
import unicodedata
from typing import Any, Literal, Optional

from app.clients.base import ServiceClientError
from app.clients.qbittorrent_client import QBittorrentClient

TV_MARKER_RE = re.compile(
    r"(?<![a-z0-9])(s\d{1,2}(?:e\d{1,3})?|season[ ._-]?\d{1,2}|temporada[ ._-]?\d{1,2}|complete|pack)(?![a-z0-9])",
    re.IGNORECASE,
)


def _normalize_text(value: str) -> str:
    """Elimina acentos y puntuación dejando palabras separadas por un solo espacio."""
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9]+", " ", ascii_only.lower()).strip()
    return cleaned


def _category_compatible(category: str, media_type: Literal["movie", "tv"]) -> bool:
    cat = category.strip().lower()
    if not cat:
        return True
    if media_type == "movie":
        if any(tag in cat for tag in ("sonarr", "tv", "serie")):
            return False
        return True
    if any(tag in cat for tag in ("radarr", "movie", "peli")):
        return False
    return True


def _matches_torrent_name(
    torrent_name: str,
    *,
    media_type: Literal["movie", "tv"],
    titles: list[str],
    year: Optional[str] = None,
) -> bool:
    """Coincidencia estricta por nombre de release como respaldo cuando el hash no está en historial."""
    norm_name = _normalize_text(torrent_name)
    if not norm_name:
        return False
    padded_name = f" {norm_name} "

    for raw_title in titles:
        norm_title = _normalize_text(raw_title)
        if not norm_title:
            continue
        words = norm_title.split()
        # Evitar falsos positivos con títulos ultracortos de 1 sola palabra (< 5 caracteres)
        if len(words) == 1 and len(norm_title) < 5:
            continue

        if f" {norm_title} " not in padded_name:
            continue

        if media_type == "movie":
            if year and year.isdigit():
                if f" {year} " in padded_name:
                    return True
            elif len(words) >= 2 and len(norm_title) >= 8:
                return True
        else:
            if TV_MARKER_RE.search(torrent_name):
                return True

    return False


def collect_hashes_from_records(records: list[dict[str, Any]]) -> set[str]:
    """Extrae todos los `downloadId` (hashes) de registros de cola o historial de Radarr/Sonarr."""
    hashes: set[str] = set()
    for rec in records:
        if not isinstance(rec, dict):
            continue
        dl_id = str(rec.get("downloadId") or "").strip().lower()
        if dl_id and len(dl_id) >= 16:
            hashes.add(dl_id)
    return hashes


async def purge_torrents_from_qbit(
    qbit: Optional[QBittorrentClient],
    *,
    known_hashes: set[str],
    media_type: Literal["movie", "tv"],
    titles: list[str],
    year: Optional[str] = None,
    delete_files: bool = True,
) -> int:
    """Elimina de qBittorrent todos los torrents activos o en seeding asociados al título."""
    if not qbit or not qbit.is_configured:
        return 0

    normalized_hashes = {h.strip().lower() for h in known_hashes if h and h.strip()}
    matched_primary_hashes: set[str] = set()

    try:
        torrents = await qbit.get_torrents()
    except ServiceClientError:
        # Si falla el listado pero tenemos hashes conocidos, intentar borrado directo
        if normalized_hashes:
            try:
                await qbit.delete_torrents("|".join(sorted(normalized_hashes)), delete_files=delete_files)
                return len(normalized_hashes)
            except ServiceClientError:
                return 0
        return 0

    for torrent in torrents:
        if not isinstance(torrent, dict):
            continue
        primary_hash = str(torrent.get("hash") or "").strip().lower()
        if not primary_hash:
            continue

        candidate_hashes = {
            str(torrent.get(k) or "").strip().lower()
            for k in ("hash", "infohash_v1", "infohash_v2")
            if torrent.get(k)
        }

        # 1. Coincidencia exacta por hash (cola + historial completo de Radarr/Sonarr)
        if candidate_hashes & normalized_hashes:
            matched_primary_hashes.add(primary_hash)
            continue

        # 2. Respaldo estricto por categoría + título + año/marcador SxxExx (torrents manuales/huérfanos)
        category = str(torrent.get("category") or "")
        torrent_name = str(torrent.get("name") or "")
        if _category_compatible(category, media_type) and _matches_torrent_name(
            torrent_name,
            media_type=media_type,
            titles=titles,
            year=year,
        ):
            matched_primary_hashes.add(primary_hash)

    # Añadir hashes conocidos que no aparecieron en torrents/info (por si qBit usa otro infohash)
    hashes_to_delete = sorted(matched_primary_hashes)
    if not hashes_to_delete and normalized_hashes:
        hashes_to_delete = sorted(normalized_hashes)

    if not hashes_to_delete:
        return 0

    try:
        await qbit.delete_torrents("|".join(hashes_to_delete), delete_files=delete_files)
        return len(matched_primary_hashes) if matched_primary_hashes else len(hashes_to_delete)
    except ServiceClientError:
        return 0

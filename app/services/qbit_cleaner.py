"""Utilidades compartidas para localizar y eliminar por completo torrents en qBittorrent."""

import asyncio
import logging
import re
import unicodedata
from typing import Any, Literal, Optional

from app.clients.base import ServiceClientError
from app.clients.qbittorrent_client import QBittorrentClient

logger = logging.getLogger(__name__)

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
        # Evitar falsos positivos con títulos ultracortos (< 3 chars), y para 3–4 chars exigir prefijo en series TV
        if len(words) == 1 and len(norm_title) < 3:
            continue
        if len(words) == 1 and len(norm_title) < 5:
            if media_type == "tv" and norm_name.startswith(f"{norm_title} ") and TV_MARKER_RE.search(torrent_name):
                return True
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
    exact_names: Optional[list[str]] = None,
    delete_files: bool = True,
) -> int:
    """Elimina de qBittorrent todos los torrents activos o en seeding asociados al título."""
    if not qbit or not qbit.is_configured:
        return 0

    normalized_hashes = {h.strip().lower() for h in known_hashes if h and h.strip()}
    exact_raw = {n.strip().lower() for n in (exact_names or []) if n and n.strip()}
    exact_norm = {_normalize_text(n) for n in (exact_names or []) if n and _normalize_text(n)}
    matched_primary_hashes: set[str] = set()
    seen_candidate_hashes: set[str] = set()

    try:
        torrents = await qbit.get_torrents()
    except ServiceClientError as exc:
        logger.warning("No se pudo listar qBittorrent antes de borrar (%s)", exc.message)
        # Si falla el listado pero tenemos hashes conocidos, intentar parada + borrado directo
        if normalized_hashes:
            joined = "|".join(sorted(normalized_hashes))
            if delete_files:
                try:
                    await qbit.stop_torrents(joined)
                except ServiceClientError as stop_exc:
                    logger.debug("No se pudo detener torrents antes de borrar: %s", stop_exc.message)
            try:
                logger.info(
                    "Borrando %d hash(es) directo en qBittorrent (deleteFiles=%s)",
                    len(normalized_hashes),
                    delete_files,
                )
                await qbit.delete_torrents(joined, delete_files=delete_files)
                return len(normalized_hashes)
            except ServiceClientError as del_exc:
                logger.warning("Error borrando hashes directos en qBittorrent: %s", del_exc.message)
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
        seen_candidate_hashes.update(candidate_hashes)

        # 1. Coincidencia exacta por hash (cola + historial completo de Radarr/Sonarr)
        if candidate_hashes & normalized_hashes:
            matched_primary_hashes.add(primary_hash)
            continue

        # 2. Coincidencia exacta por nombre de torrent/release (cancelación directa en Descargas)
        category = str(torrent.get("category") or "")
        torrent_name = str(torrent.get("name") or "")
        if _category_compatible(category, media_type) and (
            (torrent_name.strip().lower() in exact_raw)
            or (_normalize_text(torrent_name) in exact_norm)
        ):
            matched_primary_hashes.add(primary_hash)
            continue

        # 3. Respaldo estricto por categoría + título + año/marcador SxxExx (torrents manuales/huérfanos)
        if _category_compatible(category, media_type) and _matches_torrent_name(
            torrent_name,
            media_type=media_type,
            titles=titles,
            year=year,
        ):
            matched_primary_hashes.add(primary_hash)

    # Conservar primary_hashes coincidentes + cualquier hash conocido que no apareciera en candidate_hashes
    unmatched_known = normalized_hashes - seen_candidate_hashes
    hashes_to_delete = sorted(matched_primary_hashes | unmatched_known)

    if not hashes_to_delete:
        return 0

    joined = "|".join(hashes_to_delete)
    if delete_files:
        try:
            await qbit.stop_torrents(joined)
        except ServiceClientError as exc:
            logger.debug("No se pudo detener torrents previos al borrado: %s", exc.message)

    try:
        logger.info(
            "Purgando %d torrent(s) en qBittorrent (%s, deleteFiles=%s)",
            len(hashes_to_delete),
            joined,
            delete_files,
        )
        await qbit.delete_torrents(joined, delete_files=delete_files)
    except ServiceClientError as exc:
        logger.warning("Fallo al borrar torrents en qBittorrent (%s): %s", joined, exc.message)
        return 0

    # Verificar que los torrents realmente desaparecieron; reintentar una vez si alguno persiste
    if matched_primary_hashes:
        try:
            remaining_list = await qbit.get_torrents()
            remaining_hashes = {
                str(t.get("hash") or "").strip().lower()
                for t in remaining_list
                if isinstance(t, dict) and t.get("hash")
            }
            still_present = sorted(matched_primary_hashes & remaining_hashes)
            if still_present:
                await asyncio.sleep(0.15)
                retry_joined = "|".join(still_present)
                logger.warning(
                    "Torrent(s) aún presentes en qBittorrent tras borrar (%s); reintentando con deleteFiles=%s",
                    retry_joined,
                    delete_files,
                )
                await qbit.delete_torrents(retry_joined, delete_files=delete_files)
        except ServiceClientError as exc:
            logger.debug("No se pudo verificar estado post-borrado en qBittorrent: %s", exc.message)

    return len(matched_primary_hashes) if matched_primary_hashes else len(hashes_to_delete)

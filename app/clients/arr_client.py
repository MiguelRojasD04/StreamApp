"""Cliente asíncrono reutilizable para las APIs v3 de Radarr y Sonarr."""

import time
from typing import Any, Literal, Optional
import httpx

from app.clients.base import (
    ServiceAuthError,
    ServiceClientError,
    ServiceNotConfiguredError,
    ServiceNotFoundError,
    ServiceUnavailableError,
    build_timeout,
    extract_error_detail,
)


class ArrClient:
    """Cliente para consultar y gestionar colas en Radarr y Sonarr v3."""

    def __init__(
        self,
        service_name: Literal["radarr", "sonarr"],
        base_url: str,
        api_key: str,
        timeout_seconds: float = 8.0,
    ) -> None:
        self.service_name = service_name
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=build_timeout(timeout_seconds),
            headers={"Accept": "application/json"},
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.api_key)

    async def aclose(self) -> None:
        await self._client.aclose()

    def _headers(self) -> dict[str, str]:
        return {
            "X-Api-Key": self.api_key,
            "Accept": "application/json",
        }

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        json: Optional[dict[str, Any]] = None,
    ) -> Any:
        if not self.is_configured:
            env_prefix = self.service_name.upper()
            raise ServiceNotConfiguredError(
                self.service_name,
                f"{self.service_name.capitalize()} no está configurado (falta {env_prefix}_URL o {env_prefix}_API_KEY).",
            )

        try:
            response = await self._client.request(
                method,
                path,
                params=params,
                json=json,
                headers=self._headers(),
            )
        except httpx.TimeoutException as exc:
            raise ServiceUnavailableError(
                self.service_name,
                f"Tiempo de espera agotado al conectar con {self.service_name.capitalize()}.",
            ) from exc
        except httpx.RequestError as exc:
            raise ServiceUnavailableError(
                self.service_name,
                f"No se pudo conectar con {self.service_name.capitalize()}: {exc}",
            ) from exc

        if response.status_code in (401, 403):
            raise ServiceAuthError(
                self.service_name,
                f"API Key de {self.service_name.capitalize()} inválida o rechazada.",
                status_code=response.status_code,
            )
        if response.status_code == 404:
            raise ServiceNotFoundError(
                self.service_name,
                f"Elemento no encontrado en {self.service_name.capitalize()}.",
                status_code=404,
            )
        if response.status_code >= 400:
            raise ServiceClientError(
                self.service_name,
                f"Error de {self.service_name.capitalize()} ({response.status_code}): {extract_error_detail(response)}",
                status_code=response.status_code,
            )

        if not response.content:
            return {}
        return response.json()

    async def get_queue(self, page_size: int = 200) -> list[dict[str, Any]]:
        """Obtiene todos los registros activos en la cola de Radarr o Sonarr."""
        params: dict[str, Any] = {
            "page": 1,
            "pageSize": page_size,
        }
        if self.service_name == "radarr":
            params["includeMovie"] = "true"
            params["includeUnknownMovieItems"] = "true"
        else:
            params["includeEpisode"] = "true"
            params["includeSeries"] = "true"
            params["includeUnknownSeriesItems"] = "true"

        data = await self._request("GET", "/api/v3/queue", params=params)
        if isinstance(data, dict) and isinstance(data.get("records"), list):
            return data["records"]
        if isinstance(data, list):
            return data
        return []

    async def delete_queue_item(
        self,
        queue_id: int,
        *,
        remove_from_client: bool = True,
        blocklist: bool = False,
    ) -> None:
        """Elimina un único elemento de la cola de Radarr/Sonarr."""
        params = {
            "removeFromClient": "true" if remove_from_client else "false",
            "blocklist": "true" if blocklist else "false",
        }
        await self._request("DELETE", f"/api/v3/queue/{queue_id}", params=params)

    async def delete_queue_items(
        self,
        queue_ids: list[int],
        *,
        remove_from_client: bool = True,
        blocklist: bool = False,
    ) -> None:
        """Elimina uno o varios elementos de la cola (útil para packs de temporada)."""
        if not queue_ids:
            return
        if len(queue_ids) == 1:
            await self.delete_queue_item(
                queue_ids[0],
                remove_from_client=remove_from_client,
                blocklist=blocklist,
            )
            return

        params = {
            "removeFromClient": "true" if remove_from_client else "false",
            "blocklist": "true" if blocklist else "false",
        }
        try:
            await self._request(
                "DELETE",
                "/api/v3/queue/bulk",
                params=params,
                json={"ids": queue_ids},
            )
        except ServiceClientError:
            # Fallback por si la instancia no soporta bulk delete con cuerpo JSON
            for qid in queue_ids:
                await self.delete_queue_item(
                    qid,
                    remove_from_client=remove_from_client,
                    blocklist=blocklist,
                )

    async def get_quality_profiles(self) -> list[dict[str, Any]]:
        """Obtiene los perfiles de calidad configurados en Radarr o Sonarr."""
        data = await self._request("GET", "/api/v3/qualityprofile")
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    async def health_check(self) -> dict[str, Any]:
        """Comprueba conectividad y versión del servicio *arr."""
        started = time.perf_counter()
        data = await self._request("GET", "/api/v3/system/status")
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        return {
            "version": data.get("version") if isinstance(data, dict) else None,
            "latency_ms": latency_ms,
        }

    async def find_movie_by_tmdb(self, tmdb_id: int) -> Optional[dict[str, Any]]:
        """Busca una película en Radarr por su TMDB ID."""
        data = await self._request("GET", "/api/v3/movie", params={"tmdbId": tmdb_id})
        if isinstance(data, list) and data:
            first = data[0]
            return first if isinstance(first, dict) else None
        if isinstance(data, dict) and data.get("id"):
            return data
        return None

    async def get_movies(self) -> list[dict[str, Any]]:
        """Obtiene el catálogo completo de películas en Radarr."""
        data = await self._request("GET", "/api/v3/movie")
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    async def get_movie_by_id(self, movie_id: int) -> Optional[dict[str, Any]]:
        """Obtiene una película concreta en Radarr por su ID interno."""
        data = await self._request("GET", f"/api/v3/movie/{movie_id}")
        return data if isinstance(data, dict) else None

    async def get_movie_history(self, movie_id: int) -> list[dict[str, Any]]:
        """Obtiene el historial de descargas/importaciones de una película (incluye downloadId)."""
        data = await self._request("GET", "/api/v3/history/movie", params={"movieId": movie_id})
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    async def trigger_movie_search(self, movie_id: int) -> dict[str, Any]:
        """Lanza una búsqueda manual inmediata de la película en Radarr."""
        data = await self._request(
            "POST",
            "/api/v3/command",
            json={"name": "MoviesSearch", "movieIds": [movie_id]},
        )
        return data if isinstance(data, dict) else {}

    async def get_manual_import_files(
        self,
        *,
        download_id: str,
        filter_existing_files: bool = True,
    ) -> list[dict[str, Any]]:
        """Obtiene los archivos candidatos de un downloadId listos para importación manual."""
        data = await self._request(
            "GET",
            "/api/v3/manualimport",
            params={
                "downloadId": download_id,
                "filterExistingFiles": "true" if filter_existing_files else "false",
            },
        )
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    async def trigger_manual_import(
        self,
        files: list[dict[str, Any]],
        *,
        import_mode: str = "auto",
    ) -> dict[str, Any]:
        """Ejecuta el comando ManualImport en Radarr/Sonarr para mover e importar los archivos."""
        data = await self._request(
            "POST",
            "/api/v3/command",
            json={
                "name": "ManualImport",
                "files": files,
                "importMode": import_mode,
            },
        )
        return data if isinstance(data, dict) else {}

    async def delete_movie(
        self,
        movie_id: int,
        *,
        delete_files: bool = True,
        add_import_exclusion: bool = False,
    ) -> None:
        """Elimina por completo una película de Radarr y borra sus archivos del disco."""
        await self._request(
            "DELETE",
            f"/api/v3/movie/{movie_id}",
            params={
                "deleteFiles": "true" if delete_files else "false",
                "addImportExclusion": "true" if add_import_exclusion else "false",
            },
        )

    async def get_all_series(self) -> list[dict[str, Any]]:
        """Obtiene el catálogo completo de series en Sonarr."""
        data = await self._request("GET", "/api/v3/series")
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    async def get_series_by_id(self, series_id: int) -> Optional[dict[str, Any]]:
        """Obtiene una serie concreta en Sonarr por su ID interno."""
        data = await self._request("GET", f"/api/v3/series/{series_id}")
        return data if isinstance(data, dict) else None

    async def get_series_episodes(self, series_id: int) -> list[dict[str, Any]]:
        """Lista todos los episodios de una serie en Sonarr para detectar cuáles faltan."""
        data = await self._request("GET", "/api/v3/episode", params={"seriesId": series_id})
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    async def get_series_history(self, series_id: int) -> list[dict[str, Any]]:
        """Obtiene el historial de descargas/importaciones de una serie (incluye todos los downloadId)."""
        data = await self._request("GET", "/api/v3/history/series", params={"seriesId": series_id})
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    async def trigger_series_search(self, series_id: int) -> dict[str, Any]:
        """Lanza una búsqueda manual inmediata de episodios faltantes en Sonarr."""
        data = await self._request(
            "POST",
            "/api/v3/command",
            json={"name": "SeriesSearch", "seriesId": series_id},
        )
        return data if isinstance(data, dict) else {}

    async def find_series(
        self,
        *,
        tvdb_id: Optional[int] = None,
        tmdb_id: Optional[int] = None,
        titles: Optional[list[str]] = None,
    ) -> Optional[dict[str, Any]]:
        """Busca una serie en Sonarr por TVDB ID, TMDB ID o título normalizado."""
        if tvdb_id:
            data = await self._request("GET", "/api/v3/series", params={"tvdbId": tvdb_id})
            if isinstance(data, list) and data and isinstance(data[0], dict):
                return data[0]

        all_series = await self.get_all_series()
        for entry in all_series:
            if tvdb_id and entry.get("tvdbId") == tvdb_id:
                return entry
            if tmdb_id and entry.get("tmdbId") == tmdb_id:
                return entry

        if titles:
            norm_targets = {t.strip().lower() for t in titles if t and t.strip()}
            for entry in all_series:
                entry_title = str(entry.get("title") or "").strip().lower()
                if entry_title and entry_title in norm_targets:
                    return entry
        return None

    async def delete_series(
        self,
        series_id: int,
        *,
        delete_files: bool = True,
        add_import_list_exclusion: bool = False,
    ) -> None:
        """Elimina por completo una serie de Sonarr y borra sus archivos del disco."""
        await self._request(
            "DELETE",
            f"/api/v3/series/{series_id}",
            params={
                "deleteFiles": "true" if delete_files else "false",
                "addImportListExclusion": "true" if add_import_list_exclusion else "false",
            },
        )

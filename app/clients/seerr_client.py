"""Cliente asíncrono para Seerr / Jellyseerr / Overseerr."""

import time
from typing import Any, Optional, Union
from urllib.parse import quote
import httpx

from app.clients.base import (
    ServiceAuthError,
    ServiceClientError,
    ServiceConflictError,
    ServiceNotConfiguredError,
    ServiceNotFoundError,
    ServiceUnavailableError,
    build_timeout,
    extract_error_detail,
)


class SeerrClient:
    """Encapsula las llamadas REST a la API v1 de Seerr."""

    service_name = "seerr"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        default_language: str = "es",
        timeout_seconds: float = 8.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.default_language = default_language or "es"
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
            raise ServiceNotConfiguredError(
                self.service_name,
                "Seerr no está configurado (falta SEERR_URL o SEERR_API_KEY).",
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
                "Tiempo de espera agotado al conectar con Seerr.",
            ) from exc
        except httpx.RequestError as exc:
            raise ServiceUnavailableError(
                self.service_name,
                f"No se pudo conectar con Seerr: {exc}",
            ) from exc

        if response.status_code in (401, 403):
            raise ServiceAuthError(
                self.service_name,
                "API Key de Seerr rechazada o sin permisos.",
                status_code=response.status_code,
            )
        if response.status_code == 404:
            raise ServiceNotFoundError(
                self.service_name,
                extract_error_detail(response),
                status_code=404,
            )
        if response.status_code == 409:
            raise ServiceConflictError(
                self.service_name,
                "Este contenido ya fue solicitado previamente.",
                status_code=409,
            )
        if response.status_code >= 400:
            raise ServiceClientError(
                self.service_name,
                f"Error de Seerr ({response.status_code}): {extract_error_detail(response)}",
                status_code=response.status_code,
            )

        if not response.content:
            return {}
        return response.json()

    async def search(
        self,
        query: str,
        page: int = 1,
        language: Optional[str] = None,
    ) -> dict[str, Any]:
        """Busca películas y series en Seerr codificando espacios como %20."""
        lang = language or self.default_language
        encoded_query = quote(query.strip(), safe="")
        encoded_lang = quote(lang, safe="")
        path = f"/api/v1/search?query={encoded_query}&page={page}&language={encoded_lang}"
        return await self._request("GET", path)

    async def discover_trending(
        self,
        page: int = 1,
        language: Optional[str] = None,
    ) -> dict[str, Any]:
        """Obtiene tendencias actuales para la vista inicial de Explorar."""
        lang = language or self.default_language
        return await self._request(
            "GET",
            "/api/v1/discover/trending",
            params={"page": page, "language": lang},
        )

    async def get_movie(
        self,
        tmdb_id: int,
        language: Optional[str] = None,
    ) -> dict[str, Any]:
        """Obtiene el detalle completo de una película en Seerr."""
        lang = language or self.default_language
        return await self._request(
            "GET",
            f"/api/v1/movie/{tmdb_id}",
            params={"language": lang},
        )

    async def get_tv(
        self,
        tmdb_id: int,
        language: Optional[str] = None,
    ) -> dict[str, Any]:
        """Obtiene el detalle completo de una serie y sus temporadas en Seerr."""
        lang = language or self.default_language
        return await self._request(
            "GET",
            f"/api/v1/tv/{tmdb_id}",
            params={"language": lang},
        )

    async def get_radarr_servers(self) -> list[dict[str, Any]]:
        """Lista los servidores Radarr configurados en Seerr (incluye flag is4k y perfil por defecto)."""
        data = await self._request("GET", "/api/v1/service/radarr")
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    async def get_sonarr_servers(self) -> list[dict[str, Any]]:
        """Lista los servidores Sonarr configurados en Seerr (incluye flag is4k y perfil por defecto)."""
        data = await self._request("GET", "/api/v1/service/sonarr")
        return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []

    async def create_request(
        self,
        media_type: str,
        media_id: int,
        seasons: Optional[Union[list[int], str]] = None,
        is_4k: bool = False,
        tvdb_id: Optional[int] = None,
        server_id: Optional[int] = None,
        profile_id: Optional[int] = None,
        root_folder: Optional[str] = None,
    ) -> dict[str, Any]:
        """Envía una solicitud de película o serie a Seerr."""
        payload: dict[str, Any] = {
            "mediaType": media_type,
            "mediaId": media_id,
            "is4k": is_4k,
        }
        if media_type == "tv":
            payload["seasons"] = seasons if seasons is not None else "all"
            if isinstance(tvdb_id, int) and tvdb_id > 0:
                payload["tvdbId"] = tvdb_id
        if isinstance(server_id, int):
            payload["serverId"] = server_id
        if isinstance(profile_id, int) and profile_id > 0:
            payload["profileId"] = profile_id
        if root_folder and isinstance(root_folder, str) and root_folder.strip():
            payload["rootFolder"] = root_folder.strip()

        return await self._request("POST", "/api/v1/request", json=payload)

    async def health_check(self) -> dict[str, Any]:
        """Comprueba conectividad y versión de Seerr."""
        started = time.perf_counter()
        data = await self._request("GET", "/api/v1/status")
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        return {
            "version": data.get("version") if isinstance(data, dict) else None,
            "latency_ms": latency_ms,
        }

    async def delete_request(self, request_id: int) -> None:
        """Elimina una solicitud concreta en Seerr."""
        await self._request("DELETE", f"/api/v1/request/{request_id}")

    async def get_requests(
        self,
        *,
        take: int = 50,
        skip: int = 0,
        filter_status: str = "all",
        sort: str = "added",
    ) -> dict[str, Any]:
        """Lista las solicitudes registradas en Seerr ordenadas por fecha."""
        return await self._request(
            "GET",
            "/api/v1/request",
            params={
                "take": take,
                "skip": skip,
                "filter": filter_status,
                "sort": sort,
            },
        )

    async def delete_media(self, seerr_media_id: int) -> None:
        """Elimina el registro de media (y sus solicitudes) en Seerr para resetear su estado."""
        await self._request("DELETE", f"/api/v1/media/{seerr_media_id}")

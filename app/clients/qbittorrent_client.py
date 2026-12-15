"""Cliente asíncrono para qBittorrent WebUI API v2 con re-autenticación automática."""

import asyncio
import logging
import time
from typing import Any, Optional
import httpx

logger = logging.getLogger(__name__)

from app.clients.base import (
    ServiceAuthError,
    ServiceClientError,
    ServiceNotConfiguredError,
    ServiceUnavailableError,
    build_timeout,
    extract_error_detail,
)


class QBittorrentClient:
    """Gestiona sesión por cookie (SID) y consultas en tiempo real a qBittorrent."""

    service_name = "qbittorrent"

    def __init__(
        self,
        base_url: str,
        username: str = "",
        password: str = "",
        timeout_seconds: float = 8.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.username = username
        self.password = password
        self._authenticated = False
        self._auth_lock = asyncio.Lock()
        self._client = httpx.AsyncClient(
            base_url=self.base_url,
            timeout=build_timeout(timeout_seconds),
            headers={"Referer": self.base_url, "Origin": self.base_url},
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url)

    @property
    def _has_credentials(self) -> bool:
        return bool(self.username or self.password)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def login(self, force: bool = False) -> None:
        """Autentica contra POST /api/v2/auth/login y guarda la cookie de sesión."""
        if not self.is_configured:
            raise ServiceNotConfiguredError(
                self.service_name,
                "qBittorrent no está configurado (falta QBIT_URL).",
            )

        if not self._has_credentials:
            # Permite operar si qBittorrent tiene bypass de autenticación en subred local
            self._authenticated = True
            return

        async with self._auth_lock:
            if self._authenticated and not force:
                return

            try:
                response = await self._client.post(
                    "/api/v2/auth/login",
                    data={
                        "username": self.username,
                        "password": self.password,
                    },
                    headers={"Referer": self.base_url, "Origin": self.base_url},
                )
            except httpx.TimeoutException as exc:
                raise ServiceUnavailableError(
                    self.service_name,
                    "Tiempo de espera agotado al autenticar en qBittorrent.",
                ) from exc
            except httpx.RequestError as exc:
                raise ServiceUnavailableError(
                    self.service_name,
                    f"No se pudo conectar con qBittorrent: {exc}",
                ) from exc

            body = response.text.strip()
            if response.status_code == 403 or body.lower().startswith("fails"):
                self._authenticated = False
                raise ServiceAuthError(
                    self.service_name,
                    "Credenciales de qBittorrent incorrectas o IP bloqueada.",
                    status_code=403,
                )
            if response.status_code >= 400:
                self._authenticated = False
                raise ServiceClientError(
                    self.service_name,
                    f"Error en login de qBittorrent ({response.status_code}): {body or 'error desconocido'}",
                    status_code=response.status_code,
                )

            self._authenticated = True

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        data: Optional[dict[str, Any]] = None,
        retry_on_403: bool = True,
    ) -> httpx.Response:
        if not self.is_configured:
            raise ServiceNotConfiguredError(
                self.service_name,
                "qBittorrent no está configurado (falta QBIT_URL).",
            )

        if not self._authenticated and self._has_credentials:
            await self.login()

        try:
            response = await self._client.request(
                method,
                path,
                params=params,
                data=data,
                headers={"Referer": self.base_url, "Origin": self.base_url},
            )
        except httpx.TimeoutException as exc:
            raise ServiceUnavailableError(
                self.service_name,
                "Tiempo de espera agotado al consultar qBittorrent.",
            ) from exc
        except httpx.RequestError as exc:
            raise ServiceUnavailableError(
                self.service_name,
                f"No se pudo conectar con qBittorrent: {exc}",
            ) from exc

        # Re-autenticación automática si caducó la cookie SID
        if response.status_code == 403 and retry_on_403 and self._has_credentials:
            self._authenticated = False
            await self.login(force=True)
            return await self._request(
                method,
                path,
                params=params,
                data=data,
                retry_on_403=False,
            )

        if response.status_code in (401, 403):
            raise ServiceAuthError(
                self.service_name,
                "Sesión de qBittorrent rechazada (revisa QBIT_USERNAME y QBIT_PASSWORD).",
                status_code=response.status_code,
            )
        if response.status_code >= 400:
            raise ServiceClientError(
                self.service_name,
                f"Error de qBittorrent ({response.status_code}): {extract_error_detail(response)}",
                status_code=response.status_code,
            )

        return response

    async def get_torrents(self) -> list[dict[str, Any]]:
        """Obtiene la lista completa de torrents con velocidad, progreso y ETA."""
        response = await self._request("GET", "/api/v2/torrents/info")
        payload = response.json()
        return payload if isinstance(payload, list) else []

    async def stop_torrents(self, hashes: str) -> None:
        """Detiene uno o varios torrents (stop en qBit 5.x, fallback pause en 4.x)."""
        try:
            await self._request(
                "POST",
                "/api/v2/torrents/stop",
                data={"hashes": hashes},
            )
        except ServiceClientError as exc:
            if exc.status_code == 404:
                await self._request(
                    "POST",
                    "/api/v2/torrents/pause",
                    data={"hashes": hashes},
                )
            else:
                raise

    async def delete_torrents(
        self,
        hashes: str,
        *,
        delete_files: bool = True,
    ) -> None:
        """Elimina uno o varios torrents (separados por `|`) de qBittorrent."""
        delete_flag = "true" if delete_files else "false"
        logger.info(
            "Enviando /api/v2/torrents/delete a qBittorrent (hashes=%s, deleteFiles=%s)",
            hashes,
            delete_flag,
        )
        await self._request(
            "POST",
            "/api/v2/torrents/delete",
            data={
                "hashes": hashes,
                "deleteFiles": delete_flag,
            },
        )

    async def health_check(self) -> dict[str, Any]:
        """Comprueba conectividad, autenticación y versión de qBittorrent."""
        started = time.perf_counter()
        response = await self._request("GET", "/api/v2/app/version")
        latency_ms = round((time.perf_counter() - started) * 1000, 1)
        version = response.text.strip() or None
        return {
            "version": version,
            "latency_ms": latency_ms,
        }

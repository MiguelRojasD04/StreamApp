"""Punto de entrada FastAPI: BFF REST para la app nativa iOS StreamApp."""

from contextlib import asynccontextmanager
import logging
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.clients import ArrClient, QBittorrentClient, SeerrClient
from app.config import Settings, get_settings
from app.routers import downloads_router, health_router, media_router
from app.services import DownloadsService, MediaService


def create_app(custom_settings: Settings | None = None) -> FastAPI:
    """Factoría de la aplicación FastAPI para producción y tests."""
    settings = custom_settings or get_settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        seerr_client = SeerrClient(
            base_url=settings.seerr_url,
            api_key=settings.seerr_api_key,
            default_language=settings.seerr_language,
            timeout_seconds=settings.http_timeout_seconds,
        )
        radarr_client = ArrClient(
            service_name="radarr",
            base_url=settings.radarr_url,
            api_key=settings.radarr_api_key,
            timeout_seconds=settings.http_timeout_seconds,
        )
        sonarr_client = ArrClient(
            service_name="sonarr",
            base_url=settings.sonarr_url,
            api_key=settings.sonarr_api_key,
            timeout_seconds=settings.http_timeout_seconds,
        )
        qbit_client = QBittorrentClient(
            base_url=settings.qbit_url,
            username=settings.qbit_username,
            password=settings.qbit_password,
            timeout_seconds=settings.http_timeout_seconds,
        )

        app.state.settings = settings
        app.state.seerr_client = seerr_client
        app.state.radarr_client = radarr_client
        app.state.sonarr_client = sonarr_client
        app.state.qbit_client = qbit_client
        app.state.media_service = MediaService(
            seerr_client=seerr_client,
            radarr_client=radarr_client,
            sonarr_client=sonarr_client,
            qbit_client=qbit_client,
            radarr_hd_profile_id=settings.radarr_hd_profile_id,
            radarr_4k_profile_id=settings.radarr_4k_profile_id,
            sonarr_hd_profile_id=settings.sonarr_hd_profile_id,
            sonarr_4k_profile_id=settings.sonarr_4k_profile_id,
        )
        app.state.downloads_service = DownloadsService(
            radarr_client=radarr_client,
            sonarr_client=sonarr_client,
            qbit_client=qbit_client,
            seerr_client=seerr_client,
            include_orphan_seeding=settings.qbit_include_orphan_seeding,
        )

        try:
            yield
        finally:
            await seerr_client.aclose()
            await radarr_client.aclose()
            await sonarr_client.aclose()
            await qbit_client.aclose()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Registrar routers REST del BFF
    app.include_router(health_router)
    app.include_router(media_router)
    app.include_router(downloads_router)

    @app.get("/", include_in_schema=False)
    async def root_info() -> dict[str, str]:
        return {
            "app": settings.app_name,
            "version": settings.app_version,
            "health": "/api/health",
            "docs": "/api/docs",
        }

    return app


app = create_app()

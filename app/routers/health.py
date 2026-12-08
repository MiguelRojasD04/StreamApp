"""Endpoints de salud del contenedor y conectividad con los servicios del stack."""

import asyncio
from datetime import datetime, timezone
from typing import Any, Literal
from fastapi import APIRouter, Depends, Request

from app.clients.base import ServiceClientError, ServiceNotConfiguredError
from app.schemas.health import HealthResponse, ServiceHealth
from app.security import verify_app_token

router = APIRouter(prefix="/api", tags=["health"])


async def _probe_service(name: str, client: Any) -> ServiceHealth:
    if not client.is_configured:
        return ServiceHealth(
            name=name,
            configured=False,
            status="unconfigured",
            detail="Faltan variables de entorno para este servicio.",
        )
    try:
        info = await client.health_check()
        return ServiceHealth(
            name=name,
            configured=True,
            status="ok",
            latency_ms=info.get("latency_ms"),
            version=info.get("version"),
            detail="Conectado",
        )
    except ServiceNotConfiguredError as exc:
        return ServiceHealth(
            name=name,
            configured=False,
            status="unconfigured",
            detail=exc.message,
        )
    except ServiceClientError as exc:
        return ServiceHealth(
            name=name,
            configured=True,
            status="error",
            detail=exc.message,
        )
    except Exception as exc:  # noqa: BLE001
        return ServiceHealth(
            name=name,
            configured=True,
            status="error",
            detail=f"Error inesperado: {exc}",
        )


@router.get("/health/live")
async def liveness_probe() -> dict[str, str]:
    """Probe ultraligero para el HEALTHCHECK de Docker."""
    return {"status": "ok"}


@router.get("/health", response_model=HealthResponse, dependencies=[Depends(verify_app_token)])
async def get_health(request: Request) -> HealthResponse:
    """Comprueba en paralelo el estado de Seerr, Radarr, Sonarr y qBittorrent."""
    settings = request.app.state.settings
    clients = {
        "seerr": request.app.state.seerr_client,
        "radarr": request.app.state.radarr_client,
        "sonarr": request.app.state.sonarr_client,
        "qbittorrent": request.app.state.qbit_client,
    }

    results = await asyncio.gather(
        *(_probe_service(name, client) for name, client in clients.items())
    )
    services_map = {item.name: item for item in results}

    configured_services = [svc for svc in results if svc.configured]
    ok_count = sum(1 for svc in configured_services if svc.status == "ok")

    overall: Literal["ok", "degraded", "error"]
    if not configured_services:
        overall = "degraded"
    elif ok_count == len(configured_services):
        overall = "ok"
    elif ok_count > 0:
        overall = "degraded"
    else:
        overall = "error"

    return HealthResponse(
        status=overall,
        app=settings.app_name,
        version=settings.app_version,
        timestamp=datetime.now(timezone.utc).isoformat(),
        services=services_map,
    )

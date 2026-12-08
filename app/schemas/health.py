"""Schemas Pydantic para el endpoint de salud (/api/health)."""

from typing import Literal, Optional
from pydantic import BaseModel, Field


class ServiceHealth(BaseModel):
    """Estado de conectividad individual con cada servicio del stack."""

    name: str
    configured: bool
    status: Literal["ok", "degraded", "error", "unconfigured"]
    latency_ms: Optional[float] = None
    version: Optional[str] = None
    detail: Optional[str] = None


class HealthResponse(BaseModel):
    """Respuesta consolidada de salud del BFF y sus servicios upstream."""

    status: Literal["ok", "degraded", "error"]
    app: str
    version: str
    timestamp: str
    services: dict[str, ServiceHealth] = Field(default_factory=dict)

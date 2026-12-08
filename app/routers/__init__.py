"""Routers FastAPI del BFF."""

from app.routers.downloads import router as downloads_router
from app.routers.health import router as health_router
from app.routers.media import router as media_router

__all__ = ["downloads_router", "health_router", "media_router"]

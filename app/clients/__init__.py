"""Clientes HTTP asíncronos para los servicios del stack multimedia."""

from app.clients.arr_client import ArrClient
from app.clients.base import (
    ServiceAuthError,
    ServiceClientError,
    ServiceConflictError,
    ServiceNotConfiguredError,
    ServiceNotFoundError,
    ServiceUnavailableError,
)
from app.clients.qbittorrent_client import QBittorrentClient
from app.clients.seerr_client import SeerrClient

__all__ = [
    "ArrClient",
    "QBittorrentClient",
    "SeerrClient",
    "ServiceAuthError",
    "ServiceClientError",
    "ServiceConflictError",
    "ServiceNotConfiguredError",
    "ServiceNotFoundError",
    "ServiceUnavailableError",
]

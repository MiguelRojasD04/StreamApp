"""Excepciones y utilidades compartidas por todos los clientes HTTP."""

from typing import Any, Optional
import httpx


class ServiceClientError(Exception):
    """Error base para incidencias al comunicarse con un servicio del stack."""

    def __init__(
        self,
        service: str,
        message: str,
        status_code: Optional[int] = None,
    ) -> None:
        self.service = service
        self.message = message
        self.status_code = status_code
        super().__init__(f"[{service}] {message}")


class ServiceNotConfiguredError(ServiceClientError):
    """El servicio no tiene URL o credenciales configuradas."""


class ServiceAuthError(ServiceClientError):
    """Credenciales o API Key inválidas/rechazadas."""


class ServiceUnavailableError(ServiceClientError):
    """Timeout, DNS o error de conexión con el servicio."""


class ServiceNotFoundError(ServiceClientError):
    """Recurso no encontrado en el servicio upstream."""


class ServiceConflictError(ServiceClientError):
    """Conflicto en el servicio upstream (ej. solicitud duplicada)."""


def build_timeout(total_seconds: float) -> httpx.Timeout:
    """Construye una política de timeouts conservadora para red local Docker."""
    connect = min(3.5, total_seconds)
    return httpx.Timeout(
        connect=connect,
        read=total_seconds,
        write=total_seconds,
        pool=total_seconds,
    )


def extract_error_detail(response: httpx.Response) -> str:
    """Extrae un mensaje de error limpio desde una respuesta JSON o texto."""
    try:
        payload: Any = response.json()
        if isinstance(payload, dict):
            for key in ("message", "error", "detail", "title"):
                value = payload.get(key)
                if isinstance(value, str) and value.strip():
                    return value.strip()
        elif isinstance(payload, list) and payload:
            first = payload[0]
            if isinstance(first, dict) and first.get("errorMessage"):
                return str(first["errorMessage"]).strip()
    except ValueError:
        pass

    text = response.text.strip()
    if text:
        return text[:200]
    return f"HTTP {response.status_code}"

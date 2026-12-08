"""Dependencia de autenticación opcional mediante cabecera X-App-Token."""

import hmac
from typing import Optional
from fastapi import Header, HTTPException, Request, status


async def verify_app_token(
    request: Request,
    x_app_token: Optional[str] = Header(default=None, alias="X-App-Token"),
) -> None:
    """Valida X-App-Token únicamente cuando APP_TOKEN tiene valor en el servidor."""
    expected = (request.app.state.settings.app_token or "").strip()
    if not expected:
        return

    provided = (x_app_token or "").strip()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de acceso inválido o ausente (X-App-Token).",
        )

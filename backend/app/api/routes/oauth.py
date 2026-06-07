from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import get_app_settings
from app.core.config import Settings
from app.services.external.oauth_service import OAuthError, OAuthService

router = APIRouter(prefix="/api/v1/oauth/google", tags=["oauth"])


@router.get("/authorize/{account_id}")
async def start_google_oauth(account_id: str, settings: Settings = Depends(get_app_settings)) -> dict:
    service = OAuthService(
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        redirect_uri=settings.google_redirect_uri,
    )
    return {"authorization_url": service.get_authorization_url(account_id)}


@router.get("/callback")
async def oauth_callback(
    code: str = Query(...),
    state: str = Query(...),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    service = OAuthService(
        client_id=settings.google_client_id,
        client_secret=settings.google_client_secret,
        redirect_uri=settings.google_redirect_uri,
    )
    try:
        return service.exchange_code(code=code, state=state)
    except OAuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

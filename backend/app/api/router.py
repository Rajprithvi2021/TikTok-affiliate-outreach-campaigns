from __future__ import annotations

from fastapi import APIRouter

from app.api.routes.gmail import router as gmail_router
from app.api.routes.health import router as health_router
from app.api.routes.monitoring import router as monitoring_router
from app.api.routes.oauth import router as oauth_router
from app.api.routes.threads import router as threads_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(gmail_router)
api_router.include_router(oauth_router)
api_router.include_router(threads_router)
api_router.include_router(monitoring_router)

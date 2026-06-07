from __future__ import annotations

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.session import get_db_session


def get_app_settings() -> Settings:
    return get_settings()


async def get_session() -> AsyncSession:
    async for session in get_db_session():
        yield session

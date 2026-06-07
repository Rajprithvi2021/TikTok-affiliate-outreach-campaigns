"""
Repository for system settings management.

Provides database-driven configuration that can be updated without code changes.
"""
from __future__ import annotations

from typing import Any, Dict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import SystemSettings


class SystemSettingsRepository:
    """Manages system-wide settings stored in the database."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_setting(
        self,
        key: str,
        default: str | None = None,
    ) -> str | None:
        """
        Retrieve a single setting value by key.

        Args:
            key: The setting key.
            default: Default value if setting not found.

        Returns:
            The setting value or default.
        """
        result = await self.session.execute(
            select(SystemSettings).where(SystemSettings.setting_key == key)
        )
        setting = result.scalar_one_or_none()
        return setting.setting_value if setting else default

    async def get_int(self, key: str, default: int = 0) -> int:
        """Get an integer setting."""
        value = await self.get_setting(key, str(default))
        try:
            return int(value or default)
        except ValueError:
            return default

    async def get_float(self, key: str, default: float = 0.0) -> float:
        """Get a float setting."""
        value = await self.get_setting(key, str(default))
        try:
            return float(value or default)
        except ValueError:
            return default

    async def get_bool(self, key: str, default: bool = False) -> bool:
        """Get a boolean setting."""
        value = await self.get_setting(key, "false" if not default else "true")
        return str(value).lower() in ("true", "1", "yes", "on")

    async def get_dict(self, key: str, default: dict | None = None) -> dict:
        """Get a JSON-encoded dict setting."""
        import json
        
        value = await self.get_setting(key)
        if not value:
            return default or {}
        try:
            return json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return default or {}

    async def get_all_settings(self) -> Dict[str, str]:
        """Get all settings as a key-value dict."""
        result = await self.session.execute(select(SystemSettings))
        settings = result.scalars().all()
        return {s.setting_key: s.setting_value for s in settings}

    async def set_setting(
        self,
        key: str,
        value: str,
        data_type: str = "string",
        description: str | None = None,
        is_secret: bool = False,
        updated_by: str | None = None,
    ) -> SystemSettings:
        """
        Create or update a setting.

        Args:
            key: The setting key.
            value: The setting value (will be stored as string).
            data_type: The data type (string, int, float, bool, json).
            description: Human-readable description.
            is_secret: Whether this is a sensitive value.
            updated_by: Who updated this setting.

        Returns:
            The created or updated SystemSettings record.
        """
        result = await self.session.execute(
            select(SystemSettings).where(SystemSettings.setting_key == key)
        )
        setting = result.scalar_one_or_none()

        if setting is None:
            setting = SystemSettings(
                setting_key=key,
                setting_value=value,
                data_type=data_type,
                description=description,
                is_secret=is_secret,
                updated_by=updated_by,
            )
            self.session.add(setting)
        else:
            setting.setting_value = value
            setting.data_type = data_type
            if description:
                setting.description = description
            setting.is_secret = is_secret
            setting.updated_by = updated_by

        await self.session.flush()
        return setting

    async def delete_setting(self, key: str) -> bool:
        """Delete a setting."""
        result = await self.session.execute(
            select(SystemSettings).where(SystemSettings.setting_key == key)
        )
        setting = result.scalar_one_or_none()
        if setting is None:
            return False

        await self.session.delete(setting)
        await self.session.flush()
        return True

    async def ensure_defaults(self) -> None:
        """
        Ensure default system settings exist.

        Creates defaults if they don't already exist.
        """
        defaults = {
            "max_followup_stages": ("2", "int", "Maximum follow-up stages per campaign"),
            "max_retries": ("5", "int", "Maximum retry attempts for failed tasks"),
            "retry_delay_seconds": ("60", "int", "Initial delay (seconds) between retries"),
            "stale_thread_days": ("90", "int", "Days before marking thread as stale"),
            "human_review_confidence_threshold": ("0.60", "float", "Confidence threshold for human review"),
            "classification_batch_size": ("50", "int", "Batch size for bulk classification"),
            "gmail_sync_interval_minutes": ("5", "int", "Gmail sync interval (minutes)"),
        }

        for key, (value, dtype, desc) in defaults.items():
            result = await self.session.execute(
                select(SystemSettings).where(SystemSettings.setting_key == key)
            )
            if result.scalar_one_or_none() is None:
                await self.set_setting(
                    key=key,
                    value=value,
                    data_type=dtype,
                    description=desc,
                )

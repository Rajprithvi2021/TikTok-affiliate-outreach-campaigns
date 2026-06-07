import base64
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import app.api.deps as deps
from app.main import app


class FakeSession:
    async def commit(self) -> None:
        return None


async def fake_get_session():
    yield FakeSession()


def test_gmail_webhook_accepts_valid_pubsub_message() -> None:
    payload = {
        "message": {
            "data": base64.b64encode(
                json.dumps(
                    {"emailAddress": "prithvirajiitbhu@gmail.com", "historyId": "123456789"}
                ).encode("utf-8")
            ).decode("utf-8")
        }
    }

    app.dependency_overrides[deps.get_session] = fake_get_session

    try:
        with patch(
            "app.api.routes.gmail.ThreadRepository.get_account_by_email",
            new=AsyncMock(return_value=SimpleNamespace(id="11111111-1111-1111-1111-111111111111")),
        ), patch("app.api.routes.gmail.AuditRepository.create_audit_log", new=AsyncMock()), patch(
            "app.api.routes.gmail.ingest_gmail_history_task.delay",
            return_value=None,
        ):
            client = TestClient(app)
            response = client.post("/api/v1/gmail/webhook", json=payload)

        assert response.status_code == 202
    finally:
        app.dependency_overrides.clear()

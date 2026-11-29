from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI

from app.api.routes import ingest
from app.core.database import get_session
from app.core.dependencies import require_admin


@pytest.fixture(scope="session", autouse=True)
def test_database():
    """This route test supplies its own session and delivery stub."""


@pytest.mark.asyncio
async def test_email_notification_uses_admin_tenant_session(monkeypatch):
    tenant = SimpleNamespace(alert_emails=["ops@example.org"])
    result = SimpleNamespace(scalar_one_or_none=lambda: tenant)
    execute = AsyncMock(return_value=result)
    app = FastAPI()
    app.include_router(ingest.router, prefix="/api")

    async def session():
        return SimpleNamespace(execute=execute)

    async def admin():
        return SimpleNamespace(tenant="demoa")

    app.dependency_overrides[get_session] = session
    app.dependency_overrides[require_admin] = admin
    settings = SimpleNamespace(
        EMAIL_ENABLED=True, EMAIL_PROVIDER="resend", RESEND_API_KEY="fixture",
        ALERT_EMAIL_FROM="alerts@example.org",
    )
    monkeypatch.setattr(ingest, "get_settings", lambda: settings)
    delivery = AsyncMock(return_value={"status": "sent", "attempts": [{}]})
    monkeypatch.setattr(ingest, "send_email_notification", delivery)

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.post("/api/alerts/test-notification", json={"channel": "email"})

    assert response.status_code == 200
    assert response.json()["recipients"] == ["ops@example.org"]
    execute.assert_awaited_once()
    assert "demoa" in execute.await_args.args[0].compile().params.values()
    delivery.assert_awaited_once()

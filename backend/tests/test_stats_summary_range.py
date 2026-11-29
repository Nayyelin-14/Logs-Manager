from datetime import timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI

from app.api.routes import stats
from app.core.database import get_session
from app.core.dependencies import get_current_user
from app.core.security import TokenPayload


@pytest.fixture(scope="session", autouse=True)
def test_database():
    """The route test supplies an aggregate service stub."""


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("range_name", "days"),
    [(None, 7), ("1d", 1), ("3d", 3), ("7d", 7), ("30d", 30), ("unknown", 7)],
)
async def test_summary_uses_dashboard_range(monkeypatch, range_name, days):
    session = object()
    aggregate = AsyncMock(return_value={
        "total_events": 2,
        "failed_logins": 1,
        "open_alerts": 0,
        "active_sources": 1,
        "tenants": ["demoa"],
    })
    monkeypatch.setattr(stats.stats_service, "query_stats_summary", aggregate)

    async def stub_session():
        return session

    async def viewer():
        return TokenPayload(
            user_id=1, username="viewer", email="viewer@example.com",
            tenant="demoa", role="VIEWER",
        )

    app = FastAPI()
    app.include_router(stats.router, prefix="/api")
    app.dependency_overrides[get_session] = stub_session
    app.dependency_overrides[get_current_user] = viewer
    params = {"tenant": "demob", "source": "firewall"}
    if range_name is not None:
        params["range"] = range_name

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/stats/summary", params=params)

    assert response.status_code == 200
    assert response.json()["total_events"] == 2
    aggregate.assert_awaited_once()
    actual_session, start, end, tenant, source = aggregate.await_args.args
    assert actual_session is session
    assert end - start == timedelta(days=days)
    assert end.utcoffset() == timedelta(0)
    assert (tenant, source) == ("demoa", "firewall")

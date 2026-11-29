from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.api.routes.ingest import list_alert_rules, list_alerts
from app.core.security import TokenPayload


@pytest.fixture(scope="session", autouse=True)
def test_database():
    """These tests inspect the actual statements with an isolated session stub."""


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("handler", "key", "time_key", "role"),
    [
        (list_alerts, "alerts", "triggered_at", "VIEWER"),
        (list_alert_rules, "rules", "created_at", "ADMIN"),
    ],
)
@pytest.mark.parametrize(
    ("user_tenant", "requested_tenant", "scope"),
    [("demoa", "demob", "demoa"), (None, "demoa", "demoa"), (None, "all", None)],
)
@pytest.mark.parametrize("cursor_tenant", ["demoa", "demob"])
async def test_cursor_lookup_uses_effective_tenant(
    handler, key, time_key, role, user_tenant, requested_tenant, scope, cursor_tenant
):
    user = TokenPayload(
        user_id=1, username="fixture", email="fixture@example.org",
        role=role if user_tenant else "ADMIN", tenant=user_tenant,
    )
    cursor_id = "fixture-cursor"

    async def execute(statement):
        if not session.execute.call_count == 1:
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))
        where_clause = str(statement.whereclause)
        assert ".id =" in where_clause
        assert (".tenant =" in where_clause) == bool(scope)
        values = set(statement.compile().params.values())
        assert values == ({cursor_id, scope} if scope else {cursor_id})
        row = SimpleNamespace(**{time_key: datetime.now(timezone.utc)})
        return SimpleNamespace(
            scalar_one_or_none=lambda: row if scope in (None, cursor_tenant) else None
        )

    session = SimpleNamespace(execute=AsyncMock(side_effect=execute))
    result = await handler(
        tenant=requested_tenant, cursor=cursor_id, current_user=user, session=session,
    )
    assert result == {key: [], "hasNextPage": False, "newCursor": None}
    assert session.execute.await_count == (2 if scope in (None, cursor_tenant) else 1)

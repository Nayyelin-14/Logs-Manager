from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException, Request, Response

from app.api.routes import auth
from app.core.security import PASSWORD_RESET_REQUIRED


@pytest.fixture(scope="session", autouse=True)
def test_database():
    """This module exercises credential checks with a stubbed session."""


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stored_password", [None, "", PASSWORD_RESET_REQUIRED],
    ids=["null", "empty", "reset-required"],
)
async def test_active_user_without_password_is_rejected(monkeypatch, stored_password):
    user = SimpleNamespace(
        id=1, email="unit@example.com", username="unit",
        tenant=None, role="VIEWER", status="ACTIVE", password=stored_password,
    )
    result = SimpleNamespace(scalar_one_or_none=lambda: user)
    session = SimpleNamespace(execute=AsyncMock(return_value=result))
    monkeypatch.setattr(auth, "_FAILED_LOGIN_TRACKER", {})

    def reject_token_issuance(_payload):
        pytest.fail("Login reached token issuance without a stored password")

    monkeypatch.setattr(auth, "create_access_token", reject_token_issuance)
    with pytest.raises(HTTPException) as exc:
        # The decorator requires Redis. This check concerns the handler's
        # password decision and stops before issuing a token.
        await auth.login.__wrapped__(
            Request({"type": "http"}),
            auth.LoginRequest(email=user.email, password=""),
            Response(),
            session,
        )
    assert exc.value.status_code == 401

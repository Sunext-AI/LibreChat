from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from jose import jwt

from app.auth import verify_token
from app.config import Settings


def test_verify_token_returns_user_id() -> None:
    settings = Settings.model_construct(jwt_secret="secret")
    token = jwt.encode(
        {"id": "user-1", "exp": datetime.now(UTC) + timedelta(minutes=5)},
        "secret",
        algorithm="HS256",
    )

    assert verify_token(token, settings) == "user-1"


def test_verify_token_rejects_wrong_secret() -> None:
    settings = Settings.model_construct(jwt_secret="secret")
    token = jwt.encode(
        {"id": "user-1", "exp": datetime.now(UTC) + timedelta(minutes=5)},
        "wrong",
        algorithm="HS256",
    )

    with pytest.raises(HTTPException):
        verify_token(token, settings)


def test_verify_token_rejects_expired_token() -> None:
    settings = Settings.model_construct(jwt_secret="secret")
    token = jwt.encode(
        {"id": "user-1", "exp": datetime.now(UTC) - timedelta(minutes=5)},
        "secret",
        algorithm="HS256",
    )

    with pytest.raises(HTTPException):
        verify_token(token, settings)


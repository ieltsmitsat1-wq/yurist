"""Fail-closed checks added after the security review."""

from collections.abc import AsyncGenerator
from typing import cast
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import Table
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.main import create_app
from app.core import security
from app.core.config import DEFAULT_ADMIN_SESSION_SECRET, DEFAULT_INSTAGRAM_VERIFY_TOKEN, settings
from app.db.base import Base
from app.db.models.admin_credential import AdminCredential
from app.db.session import get_db_session
from app.services.instagram.service import InstagramAutomationService

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
_ADMIN_TABLE = cast(Table, AdminCredential.__table__)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)


async def _db() -> AsyncGenerator[AsyncSession, None]:
    async with SessionLocal() as session:
        yield session


@pytest.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=[_ADMIN_TABLE])
    app = create_app()
    app.dependency_overrides[get_db_session] = _db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=[_ADMIN_TABLE])


# --- deployed-server detection ---------------------------------------------------


def test_railway_counts_as_production_even_without_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.delenv("RAILWAY_ENVIRONMENT_NAME", raising=False)
    monkeypatch.delenv("RAILWAY_ENVIRONMENT", raising=False)
    monkeypatch.delenv("RAILWAY_PROJECT_ID", raising=False)
    assert settings.is_production is False
    monkeypatch.setenv("RAILWAY_ENVIRONMENT_NAME", "production")
    assert settings.is_production is True


@pytest.mark.asyncio
async def test_admin_api_closed_on_railway_without_environment(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    monkeypatch.setattr(settings, "ADMIN_API_KEY", "")
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "some-project")
    res = await client.get("/api/v1/auth/me")
    assert res.status_code == 401


# --- session signing key ------------------------------------------------------------


def test_public_default_secret_is_never_used(monkeypatch: pytest.MonkeyPatch) -> None:
    for value in ("", DEFAULT_ADMIN_SESSION_SECRET):
        monkeypatch.setattr(settings, "ADMIN_SESSION_SECRET", value)
        assert security.session_secret() != DEFAULT_ADMIN_SESSION_SECRET.encode()
        assert security.session_secret() != settings.BOT_TOKEN.encode()


def test_token_signed_with_public_default_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    import base64
    import hashlib
    import hmac
    import json
    import time

    monkeypatch.setattr(settings, "ADMIN_SESSION_SECRET", "")
    payload = base64.urlsafe_b64encode(
        json.dumps({"sub": "admin", "exp": int(time.time()) + 3600}).encode()
    ).decode().rstrip("=")
    for key in (DEFAULT_ADMIN_SESSION_SECRET, settings.BOT_TOKEN):
        forged = f"{payload}.{hmac.new(key.encode(), payload.encode(), hashlib.sha256).hexdigest()}"
        assert security.verify_session_token(forged) is None


def test_configured_secret_is_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ADMIN_SESSION_SECRET", "a-private-value-set-on-railway-0123456789")
    token = security.create_session_token("admin")
    assert security.verify_session_token(token) == "admin"


# --- CRM login ------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_default_password_refused_in_production(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "admin123")
    res = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert res.status_code == 503
    assert "ADMIN_PASSWORD" in res.json()["detail"]


@pytest.mark.asyncio
async def test_strong_password_works_in_production(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "ADMIN_USERNAME", "admin")
    monkeypatch.setattr(settings, "ADMIN_PASSWORD", "a-strong-railway-password")
    res = await client.post(
        "/api/v1/auth/login", json={"username": "admin", "password": "a-strong-railway-password"}
    )
    assert res.status_code == 200


@pytest.mark.asyncio
async def test_login_attempts_are_limited(client: AsyncClient) -> None:
    for _ in range(5):
        res = await client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
        assert res.status_code == 401
    res = await client.post(
        "/api/v1/auth/login",
        json={"username": settings.ADMIN_USERNAME, "password": settings.ADMIN_PASSWORD},
    )
    assert res.status_code == 429


@pytest.mark.asyncio
async def test_spoofed_forwarded_for_does_not_reset_the_limit(client: AsyncClient) -> None:
    for i in range(5):
        await client.post(
            "/api/v1/auth/login",
            json={"username": "admin", "password": "wrong"},
            headers={"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.7"},
        )
    res = await client.post(
        "/api/v1/auth/login",
        json={"username": "admin", "password": "wrong"},
        headers={"X-Forwarded-For": "10.9.9.9, 203.0.113.7"},
    )
    assert res.status_code == 429


# --- webhooks ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_telegram_webhook_refused_without_secret(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "WEBHOOK_SECRET", "")
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    res = await client.post(
        "/api/v1/webhook",
        json={"update_id": 1},
        headers={"X-Telegram-Bot-Api-Secret-Token": "dev_webhook_secret_for_tests"},
    )
    assert res.status_code == 403


def test_default_instagram_verify_token_refused_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    service = InstagramAutomationService()
    monkeypatch.setattr(settings, "INSTAGRAM_VERIFY_TOKEN", DEFAULT_INSTAGRAM_VERIFY_TOKEN)
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert service.verify_webhook("subscribe", DEFAULT_INSTAGRAM_VERIFY_TOKEN, "123") is None
    monkeypatch.setattr(settings, "INSTAGRAM_VERIFY_TOKEN", "my-own-token")
    assert service.verify_webhook("subscribe", "my-own-token", "123") == "123"
    assert service.verify_webhook("subscribe", "wrong", "123") is None


@pytest.mark.parametrize(
    "url, allowed",
    [
        ("https://lookaside.fbsbx.com/ig_messaging_cdn/?asset_id=1", True),
        ("https://scontent-arn2-1.xx.fbcdn.net/v/t1/audio.mp4", True),
        ("http://lookaside.fbsbx.com/x", False),
        ("https://169.254.169.254/latest/meta-data", False),
        ("https://fbcdn.net.evil.example/x", False),
        ("https://localhost:8000/api/v1/health", False),
    ],
)
def test_instagram_audio_only_from_meta_hosts(url: str, allowed: bool) -> None:
    assert InstagramAutomationService.is_meta_media_url(url) is allowed


def test_api_docs_hidden_in_production() -> None:
    with patch.object(settings, "ENVIRONMENT", "production"):
        app = create_app()
    assert app.openapi_url is None and app.docs_url is None

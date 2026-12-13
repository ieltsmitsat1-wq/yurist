"""Tests for the lawyer request Telegram Mini App (form page, signed initData, submission)."""

import hashlib
import hmac
import json
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import urlencode

import pytest
import pytest_asyncio
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.main import app
from app.api.v1 import webapp
from app.bot.handlers.public import lawyer_request as lr
from app.bot.states import LawyerRequestStates
from app.core.config import Settings, settings
from app.db.base import Base
from app.db.models.chat_message import ChatMessage
from app.db.models.lawyer_request import LawyerRequest
from app.db.models.user import User
from app.db.session import get_db_session
from app.services.lawyer_request_service import decode_attachments

CLIENT_TG_ID = 7001


def make_init_data(
    user_id: int = CLIENT_TG_ID, auth_date: int | None = None, token: str | None = None
) -> str:
    """initData signed the way Telegram signs it (core.telegram.org/bots/webapps)."""
    fields = {
        "auth_date": str(int(time.time()) if auth_date is None else auth_date),
        "query_id": "AAHdF6IQAAAAAN0XohDhrOrc",
        "user": json.dumps({"id": user_id, "first_name": "Ali", "language_code": "uz"}),
    }
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", (token or settings.BOT_TOKEN).encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


@pytest_asyncio.fixture
async def db_factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async def _override() -> AsyncIterator[AsyncSession]:
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db_session] = _override
    yield factory
    app.dependency_overrides.pop(get_db_session, None)
    await engine.dispose()


async def _add_client(
    factory: async_sessionmaker[AsyncSession], phone: str | None = "+998901112233", **extra: object
) -> User:
    async with factory() as session:
        user = User(telegram_id=CLIENT_TG_ID, full_name="Ali Valiyev", phone_number=phone, **extra)
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


def _bot() -> MagicMock:
    bot = MagicMock()
    bot.send_message = AsyncMock()
    sent = MagicMock()
    sent.document.file_id = "TG_FILE_1"
    bot.send_document = AsyncMock(return_value=sent)
    return bot


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@contextmanager
def _patches(bot: MagicMock) -> Iterator[None]:
    """The bot, two staff chats and working hours that never count as off-hours."""
    org = MagicMock(working_hours="kelishuv bo'yicha")
    with (
        patch.object(webapp, "bot", bot),
        patch.object(lr, "staff_chat_ids", AsyncMock(return_value=[-100500, -100600])),
        patch.object(lr.OrgSettingsService, "get_settings", AsyncMock(return_value=org)),
    ):
        yield


def _form(**overrides: str) -> dict[str, str]:
    data = {
        "init_data": make_init_data(),
        "region": str(lr.REGIONS["uz"].index("Buxoro")),
        "visit": "phone",
        "summary": "Ishdan noqonuniy bo'shatildim",
        "contact_time": "2",
    }
    data.update(overrides)
    return data


# --- initData check ------------------------------------------------------------


def _request() -> MagicMock:
    request = MagicMock()
    request.headers = {}
    request.client.host = "10.0.0.1"
    return request


def test_valid_init_data_is_accepted() -> None:
    data = webapp.verify_init_data(make_init_data(), _request())
    assert data.user is not None and data.user.id == CLIENT_TG_ID


def test_forged_or_tampered_init_data_is_refused() -> None:
    from fastapi import HTTPException

    forged = make_init_data(token="999:another_bots_token")
    tampered = make_init_data().replace(str(CLIENT_TG_ID), "7002")
    for raw in (forged, tampered, "user=%7B%22id%22%3A1%7D", ""):
        with pytest.raises(HTTPException) as exc:
            webapp.verify_init_data(raw, _request())
        assert exc.value.status_code == 401


def test_old_init_data_is_refused() -> None:
    from fastapi import HTTPException

    stale = make_init_data(auth_date=int(time.time()) - webapp.INIT_DATA_MAX_AGE_SECONDS - 60)
    with pytest.raises(HTTPException) as exc:
        webapp.verify_init_data(stale, _request())
    assert exc.value.status_code == 401


def test_repeated_bad_signatures_are_rate_limited() -> None:
    from fastapi import HTTPException

    codes = []
    for _ in range(12):
        with pytest.raises(HTTPException) as exc:
            webapp.verify_init_data("hash=bad&auth_date=1", _request())
        codes.append(exc.value.status_code)
    assert codes[:10] == [401] * 10 and codes[-1] == 429
    # even a valid signature waits until the window passes
    with pytest.raises(HTTPException):
        webapp.verify_init_data(make_init_data(), _request())


# --- page ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_page_serves_form_with_chat_flow_choices() -> None:
    async with _client() as client:
        page = await client.get("/webapp/lawyer-request")
        script = await client.get("/webapp/lawyer-request.js")
    assert page.status_code == 200 and script.status_code == 200
    assert "__FORM_OPTIONS__" not in page.text
    assert "Boshqa davlat" in page.text and "Ertaga" in page.text
    assert "script-src 'self' https://telegram.org" in page.headers["content-security-policy"]
    assert script.headers["content-type"].startswith("application/javascript")
    assert settings.BOT_TOKEN not in page.text + script.text


def test_option_text_cannot_close_the_script_block() -> None:
    with patch.dict(lr.REGIONS, {"uz": [*lr.REGIONS["uz"], "</script><script>alert(1)</script>"]}):
        page = webapp.render_page()
    assert "</script><script>alert(1)" not in page


def test_body_size_limit() -> None:
    assert webapp.body_too_large("/api/v1/webapp/lawyer-request", None)
    assert webapp.body_too_large("/api/v1/webapp/lawyer-request", str(webapp.MAX_BODY_BYTES + 1))
    assert not webapp.body_too_large("/api/v1/webapp/lawyer-request", "2048")
    assert not webapp.body_too_large("/api/v1/auth/login", None)


@pytest.mark.asyncio
async def test_oversized_body_is_refused_before_reading() -> None:
    async with _client() as client:
        res = await client.post(
            "/api/v1/webapp/lawyer-request",
            content=b"x",
            headers={"content-length": str(webapp.MAX_BODY_BYTES + 1)},
        )
    assert res.status_code == 413


# --- session and submission -------------------------------------------------------


@pytest.mark.asyncio
async def test_session_returns_language_and_saved_region(
    db_factory: async_sessionmaker[AsyncSession],
) -> None:
    await _add_client(db_factory, language="ru", region="Namangan")
    async with _client() as client:
        res = await client.post("/api/v1/webapp/lawyer-request/session", data={"init_data": make_init_data()})
    assert res.status_code == 200
    assert res.json() == {"lang": "ru", "region": lr.REGIONS["uz"].index("Namangan"), "has_phone": True}


@pytest.mark.asyncio
async def test_submit_creates_request_like_the_chat_flow(
    db_factory: async_sessionmaker[AsyncSession],
) -> None:
    await _add_client(db_factory)
    bot = _bot()
    with _patches(bot):
        async with _client() as client:
            res = await client.post(
                "/api/v1/webapp/lawyer-request",
                data=_form(),
                files=[("files", ("shartnoma.pdf", b"%PDF-1.4 test", "application/pdf"))],
            )
    assert res.status_code == 200, res.text
    request_id = res.json()["id"]

    async with db_factory() as session:
        saved = await session.get(LawyerRequest, request_id)
        user = (await session.execute(select(User))).scalar_one()
        logged = (await session.execute(select(ChatMessage))).scalars().all()
    assert saved is not None
    assert saved.region == "Buxoro"
    assert saved.summary == "Ishdan noqonuniy bo'shatildim"
    assert saved.contact_time == "📞 Telefon orqali · 📅 Ertaga"
    assert decode_attachments(saved.attachments) == [("document", "TG_FILE_1")]
    assert user.region == "Buxoro"  # remembered for next time, as in the chat
    assert any(f"№{request_id}" in (m.text or "") for m in logged)

    staff_cards = [c for c in bot.send_message.await_args_list if c.kwargs.get("chat_id") in (-100500, -100600)]
    assert len(staff_cards) == 2
    assert "Ilovalar:</b> 1 ta" in staff_cards[0].kwargs["text"]
    assert staff_cards[0].kwargs["reply_markup"].inline_keyboard[0][0].callback_data == f"lreq:acc:{request_id}"
    # the first chat gets the bytes, the second Telegram's file id
    first_doc = bot.send_document.await_args_list[0].kwargs["document"]
    second_doc = bot.send_document.await_args_list[1].kwargs["document"]
    assert getattr(first_doc, "filename", None) == "shartnoma.pdf"
    assert second_doc == "TG_FILE_1"
    # the client's confirmation goes to the bot chat, since the Mini App closes
    confirmation = bot.send_message.await_args_list[-1]
    assert confirmation.args[0] == CLIENT_TG_ID and f"№{request_id}" in confirmation.args[1]


@pytest.mark.asyncio
async def test_office_visit_only_where_there_is_an_office(
    db_factory: async_sessionmaker[AsyncSession],
) -> None:
    await _add_client(db_factory)
    bot = _bot()
    namangan = str(lr.REGIONS["uz"].index("Namangan"))
    with _patches(bot):
        async with _client() as client:
            office = await client.post("/api/v1/webapp/lawyer-request", data=_form(region=namangan, visit="office"))
            elsewhere = await client.post("/api/v1/webapp/lawyer-request", data=_form(visit="office"))
    async with db_factory() as session:
        first = await session.get(LawyerRequest, office.json()["id"])
        second = await session.get(LawyerRequest, elsewhere.json()["id"])
    assert first is not None and first.contact_time.startswith("🏢 Ofisga tashrif")
    assert second is not None and second.contact_time.startswith("📞 Telefon orqali")


@pytest.mark.asyncio
async def test_submit_refused_without_phone_or_valid_signature(
    db_factory: async_sessionmaker[AsyncSession],
) -> None:
    await _add_client(db_factory, phone=None)
    bot = _bot()
    with _patches(bot):
        async with _client() as client:
            no_phone = await client.post("/api/v1/webapp/lawyer-request", data=_form())
            forged = await client.post(
                "/api/v1/webapp/lawyer-request",
                data=_form(init_data=make_init_data(token="999:another_bots_token")),
            )
    assert no_phone.status_code == 403 and no_phone.json()["detail"] == "phone_required"
    assert forged.status_code == 401
    async with db_factory() as session:
        assert (await session.execute(select(LawyerRequest))).first() is None
    bot.send_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_submit_validates_choices_and_files(db_factory: async_sessionmaker[AsyncSession]) -> None:
    await _add_client(db_factory)
    bot = _bot()
    with _patches(bot):
        async with _client() as client:
            bad_region = await client.post("/api/v1/webapp/lawyer-request", data=_form(region="99"))
            empty = await client.post("/api/v1/webapp/lawyer-request", data=_form(summary="   "))
            exe = await client.post(
                "/api/v1/webapp/lawyer-request",
                data=_form(),
                files=[("files", ("virus.exe", b"MZ", "application/octet-stream"))],
            )
            too_many = await client.post(
                "/api/v1/webapp/lawyer-request",
                data=_form(),
                files=[("files", (f"r{i}.jpg", b"img", "image/jpeg")) for i in range(webapp.MAX_FILES + 1)],
            )
    assert bad_region.status_code == 400
    assert empty.json()["detail"] == "summary_required"
    assert exe.json()["detail"] == "file_type"
    assert too_many.json()["detail"] == "too_many_files"
    async with db_factory() as session:
        assert (await session.execute(select(LawyerRequest))).first() is None


@pytest.mark.asyncio
async def test_submit_is_rate_limited_per_client(db_factory: async_sessionmaker[AsyncSession]) -> None:
    await _add_client(db_factory)
    bot = _bot()
    with _patches(bot):
        async with _client() as client:
            codes = [
                (await client.post("/api/v1/webapp/lawyer-request", data=_form())).status_code
                for _ in range(4)
            ]
    assert codes == [200, 200, 200, 429]


# --- bot entry -------------------------------------------------------------------


def _state() -> FSMContext:
    return FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=10, user_id=10))


def _user(lang: str = "uz") -> MagicMock:
    user = MagicMock()
    user.id = 1
    user.telegram_id = 10
    user.language = lang
    user.phone_number = "+998901234567"
    user.region = "Buxoro"
    return user


def _private_message() -> MagicMock:
    message = MagicMock(spec=Message)
    message.chat = MagicMock(type="private")
    message.answer = AsyncMock()
    return message


@pytest.mark.asyncio
async def test_entry_offers_mini_app_and_chat_fallback() -> None:
    message = _private_message()
    state = _state()
    with patch.object(settings, "WEBAPP_URL", "https://yurist.example.app/"):
        await lr.handle_request_entry(message, state, user=_user())
    kb = message.answer.call_args.kwargs["reply_markup"]
    assert kb.inline_keyboard[0][0].web_app.url == "https://yurist.example.app/webapp/lawyer-request"
    assert kb.inline_keyboard[1][0].callback_data == "lreq:chat"
    assert await state.get_state() is None


@pytest.mark.asyncio
async def test_entry_keeps_chat_flow_without_public_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RAILWAY_PUBLIC_DOMAIN", raising=False)
    message = _private_message()
    state = _state()
    with patch.object(settings, "WEBAPP_URL", ""):
        await lr.handle_request_entry(message, state, user=_user())
    assert await state.get_state() in (
        LawyerRequestStates.waiting_summary.state,
        LawyerRequestStates.waiting_region.state,
    )


@pytest.mark.asyncio
async def test_chat_fallback_button_starts_the_old_flow() -> None:
    callback = MagicMock()
    callback.answer = AsyncMock()
    callback.message = _private_message()
    callback.message.edit_reply_markup = AsyncMock()
    state = _state()
    await lr.handle_chat_fallback(callback, state, user=_user())
    assert await state.get_state() == LawyerRequestStates.waiting_summary.state  # Buxoro: no office step


def test_webapp_base_url_needs_https(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("RAILWAY_PUBLIC_DOMAIN", raising=False)
    assert Settings(WEBAPP_URL="http://insecure.example").webapp_base_url == ""
    assert Settings(WEBAPP_URL="https://a.example/").webapp_base_url == "https://a.example"
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "web-production.up.railway.app")
    assert Settings(WEBAPP_URL="").webapp_base_url == "https://web-production.up.railway.app"

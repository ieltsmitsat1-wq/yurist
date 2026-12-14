"""Tests for the lawyer request Telegram Mini App: form page, signed initData, submission, and
payment inside the Mini App through TolovAPI (@AvtoTolovApp)."""

import asyncio
import hashlib
import hmac
import json
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import urlencode

import httpx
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
from app.db.models.service import Service
from app.db.models.transaction import Transaction
from app.db.models.user import User
from app.db.session import get_db_session
from app.services import lawyer_payment, tolovapi
from app.services.lawyer_request_service import decode_attachments

# These tests are about other features; the terms-of-use gate has its own tests.
pytestmark = pytest.mark.usefixtures("consent_given")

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
    assert res.json() == {
        "lang": "ru",
        "region": lr.REGIONS["uz"].index("Namangan"),
        "has_phone": True,
        "has_consent": True,
    }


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


# --- payment in the Mini App (TolovAPI) ------------------------------------------

SHOP_ID = "77"
SHOP_KEY = "shop-secret-key-123"
URL = "/api/v1/webapp/lawyer-request"


@contextmanager
def _shop(configured: bool = True) -> Iterator[None]:
    with (
        patch.object(settings, "TOLOVAPI_SHOP_ID", SHOP_ID if configured else ""),
        patch.object(settings, "TOLOVAPI_SHOP_KEY", SHOP_KEY if configured else ""),
    ):
        yield


@pytest_asyncio.fixture
async def priced(db_factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """A client with a phone, and a phone consultation that costs 110 000 so'm."""
    await _add_client(db_factory)
    async with db_factory() as session:
        session.add(
            Service(title_uz="Telefon orqali konsultatsiya", title_ru="Tel", price="110 000", service_type="sheet")
        )
        await session.commit()
    lawyer_payment.session_factory = db_factory
    yield db_factory
    from app.db.session import AsyncSessionLocal

    lawyer_payment.session_factory = AsyncSessionLocal


async def _submit(bot: MagicMock) -> httpx.Response:
    with _patches(bot):
        async with _client() as client:
            return await client.post(URL, data=_form())


async def _post(path: str, init_data: str | None = None) -> httpx.Response:
    async with _client() as client:
        return await client.post(path, data={"init_data": init_data or make_init_data()})


def _payment(amount: int = 110000) -> tolovapi.TolovPayment:
    return tolovapi.TolovPayment(
        payment_id="p_abc", amount=amount, card_number="8600123412341234", expires_at=time.time() + 300
    )


# --- bot message -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_bot_only_confirms_receipt_without_price_or_buttons(
    priced: async_sessionmaker[AsyncSession],
) -> None:
    bot = _bot()
    with _shop():
        res = await _submit(bot)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["payable"] is True and body["price"] == "110 000 so'm"

    to_client = [c for c in bot.send_message.await_args_list if c.args and c.args[0] == CLIENT_TG_ID]
    assert len(to_client) == 1
    text = to_client[0].args[1]
    assert f"№{body['id']}" in text and "110 000" not in text
    assert to_client[0].kwargs.get("reply_markup") is None

    async with priced() as session:
        tx = (await session.execute(select(Transaction))).scalar_one()
    assert tx.payment_method == "tolovapi" and tx.payment_status == "pending"
    assert int(tx.amount) == 110000 and tx.transaction_ref == f"lreq-{body['id']}"


@pytest.mark.asyncio
async def test_without_tolovapi_the_form_shows_only_the_price(
    priced: async_sessionmaker[AsyncSession],
) -> None:
    bot = _bot()
    with _shop(configured=False):
        res = await _submit(bot)
        start = await _post(f"{URL}/{res.json()['id']}/payment")
    assert res.json()["payable"] is False and res.json()["price"] == "110 000 so'm"
    assert start.status_code == 404
    async with priced() as session:
        assert (await session.execute(select(Transaction))).first() is None


# --- payment endpoints -----------------------------------------------------------


@pytest.mark.asyncio
async def test_payment_opens_in_the_mini_app_and_turns_paid(
    priced: async_sessionmaker[AsyncSession],
) -> None:
    bot = _bot()
    with _shop():
        request_id = (await _submit(bot)).json()["id"]
        staff_bot = _bot()
        with (
            patch.object(tolovapi, "create_payment", AsyncMock(return_value=_payment(110001))) as create,
            patch.object(lawyer_payment, "_ensure_watcher", MagicMock()),
            patch.object(lawyer_payment, "notify_bot", staff_bot),
            patch(
                "app.bot.handlers.public.lawyer_request.staff_chat_ids",
                AsyncMock(return_value=[-100500]),
            ),
        ):
            start = await _post(f"{URL}/{request_id}/payment")
            again = await _post(f"{URL}/{request_id}/payment")
            pending = await _post(f"{URL}/{request_id}/payment/status")

            active = next(iter(lawyer_payment._active.values()))
            paid = tolovapi.TolovStatus(status="paid", amount=110001, order_id=active.order_id, test=False)
            with patch.object(tolovapi, "payment_status", AsyncMock(return_value=paid)):
                assert await lawyer_payment.check_once(active) == "paid"
                await lawyer_payment.check_once(active)  # a second "paid" is not announced twice
            done = await _post(f"{URL}/{request_id}/payment/status")

    view = start.json()
    assert start.status_code == 200
    assert view["status"] == "pending" and view["amount"] == 110001
    assert view["card_number"] == "8600123412341234" and 280 <= view["expires_in"] <= 300
    assert again.json()["amount"] == 110001
    create.assert_awaited_once()  # an open payment is shown again, not opened twice
    assert create.await_args_list[-1].args[0] == 110000
    assert create.await_args_list[-1].args[1].startswith(f"lreq-{request_id}-")
    assert pending.json()["status"] == "pending"
    assert done.json() == {"status": "paid"}

    async with priced() as session:
        tx = (await session.execute(select(Transaction))).scalar_one()
    assert tx.payment_status == "completed" and tx.transaction_ref == f"lreq-{request_id}:p_abc"
    staff_bot.send_message.assert_awaited_once()
    assert staff_bot.send_message.await_args_list[-1].args[0] == -100500
    assert f"№{request_id}" in staff_bot.send_message.await_args_list[-1].args[1]
    assert "110 001" in staff_bot.send_message.await_args_list[-1].args[1]


@pytest.mark.asyncio
async def test_test_payment_is_marked_as_test(priced: async_sessionmaker[AsyncSession]) -> None:
    with _shop():
        request_id = (await _submit(_bot())).json()["id"]
        staff_bot = _bot()
        with (
            patch.object(tolovapi, "create_payment", AsyncMock(return_value=_payment())),
            patch.object(lawyer_payment, "_ensure_watcher", MagicMock()),
            patch.object(lawyer_payment, "notify_bot", staff_bot),
            patch("app.bot.handlers.public.lawyer_request.staff_chat_ids", AsyncMock(return_value=[1])),
        ):
            await _post(f"{URL}/{request_id}/payment")
            active = next(iter(lawyer_payment._active.values()))
            paid = tolovapi.TolovStatus(status="paid", amount=110000, order_id=active.order_id, test=True)
            with patch.object(tolovapi, "payment_status", AsyncMock(return_value=paid)):
                await lawyer_payment.check_once(active)
    async with priced() as session:
        tx = (await session.execute(select(Transaction))).scalar_one()
    assert tx.transaction_ref is not None and tx.transaction_ref.endswith(":test")
    assert "sinov" in staff_bot.send_message.await_args_list[-1].args[1]


@pytest.mark.asyncio
async def test_paid_status_for_another_order_is_ignored(priced: async_sessionmaker[AsyncSession]) -> None:
    with _shop():
        request_id = (await _submit(_bot())).json()["id"]
        with (
            patch.object(tolovapi, "create_payment", AsyncMock(return_value=_payment())),
            patch.object(lawyer_payment, "_ensure_watcher", MagicMock()),
        ):
            await _post(f"{URL}/{request_id}/payment")
            active = next(iter(lawyer_payment._active.values()))
            wrong = tolovapi.TolovStatus(status="paid", amount=110000, order_id="lreq-999-1", test=False)
            with patch.object(tolovapi, "payment_status", AsyncMock(return_value=wrong)):
                assert await lawyer_payment.check_once(active) == "pending"
    async with priced() as session:
        assert (await session.execute(select(Transaction))).scalar_one().payment_status == "pending"


@pytest.mark.asyncio
async def test_expired_payment_reports_cancel_and_can_be_reopened(
    priced: async_sessionmaker[AsyncSession],
) -> None:
    with _shop():
        request_id = (await _submit(_bot())).json()["id"]
        first = _payment()
        second = tolovapi.TolovPayment("p_new", 110000, "8600999988887777", time.time() + 300)
        with (
            patch.object(tolovapi, "create_payment", AsyncMock(side_effect=[first, second])),
            patch.object(tolovapi, "cancel_payment", AsyncMock()),
            patch.object(lawyer_payment, "_ensure_watcher", MagicMock()),
        ):
            await _post(f"{URL}/{request_id}/payment")
            active = next(iter(lawyer_payment._active.values()))
            cancel = tolovapi.TolovStatus(status="cancel", amount=None, order_id=None, test=False)
            with patch.object(tolovapi, "payment_status", AsyncMock(return_value=cancel)):
                await lawyer_payment.check_once(active)
            status = await _post(f"{URL}/{request_id}/payment/status")
            reopened = await _post(f"{URL}/{request_id}/payment")
    assert status.json()["status"] == "cancel"
    assert reopened.json()["status"] == "pending" and reopened.json()["card_number"] == "8600999988887777"
    async with priced() as session:
        tx = (await session.execute(select(Transaction))).scalar_one()
    assert tx.transaction_ref == f"lreq-{request_id}:p_new"


@pytest.mark.asyncio
async def test_someone_else_cannot_see_or_open_the_payment(
    priced: async_sessionmaker[AsyncSession],
) -> None:
    async with priced() as session:
        session.add(User(telegram_id=8001, full_name="Boshqa", phone_number="+998900000000"))
        await session.commit()
    with _shop():
        request_id = (await _submit(_bot())).json()["id"]
        with patch.object(tolovapi, "create_payment", AsyncMock(return_value=_payment())) as create:
            other = await _post(f"{URL}/{request_id}/payment", make_init_data(user_id=8001))
            other_status = await _post(f"{URL}/{request_id}/payment/status", make_init_data(user_id=8001))
            forged = await _post(f"{URL}/{request_id}/payment", make_init_data(token="9:other"))
    assert other.status_code == 404 and other_status.status_code == 404
    assert forged.status_code == 401
    create.assert_not_awaited()


@pytest.mark.asyncio
async def test_tolovapi_failure_is_reported_to_the_page(priced: async_sessionmaker[AsyncSession]) -> None:
    with _shop():
        request_id = (await _submit(_bot())).json()["id"]
        with patch.object(tolovapi, "create_payment", AsyncMock(side_effect=tolovapi.TolovApiError("down"))):
            res = await _post(f"{URL}/{request_id}/payment")
    assert res.status_code == 502 and res.json()["detail"] == "payment_unavailable"


@pytest.mark.asyncio
async def test_page_never_carries_the_shop_key(priced: async_sessionmaker[AsyncSession]) -> None:
    with _shop():
        async with _client() as client:
            page = await client.get("/webapp/lawyer-request")
            script = await client.get("/webapp/lawyer-request.js")
            session_res = await client.post(f"{URL}/session", data={"init_data": make_init_data()})
    for text in (page.text, script.text, session_res.text):
        assert SHOP_KEY not in text and "tolovapi.uz" not in text


@pytest.mark.asyncio
async def test_watcher_records_payment_after_the_page_is_closed(
    priced: async_sessionmaker[AsyncSession],
) -> None:
    with _shop():
        request_id = (await _submit(_bot())).json()["id"]
        statuses = iter(["pending", "paid"])

        async def fake_status(payment_id: str) -> tolovapi.TolovStatus:
            active = next(iter(lawyer_payment._active.values()))
            return tolovapi.TolovStatus(next(statuses), 110000, active.order_id, False)

        with (
            patch.object(tolovapi, "create_payment", AsyncMock(return_value=_payment())),
            patch.object(tolovapi, "payment_status", fake_status),
            patch.object(lawyer_payment, "POLL_SECONDS", 0.01),
            patch.object(lawyer_payment, "notify_bot", _bot()),
            patch("app.bot.handlers.public.lawyer_request.staff_chat_ids", AsyncMock(return_value=[])),
        ):
            await _post(f"{URL}/{request_id}/payment")
            active = next(iter(lawyer_payment._active.values()))
            assert active.task is not None
            await asyncio.wait_for(active.task, timeout=2)
    assert active.status == "paid"
    async with priced() as session:
        assert (await session.execute(select(Transaction))).scalar_one().payment_status == "completed"


# --- TolovAPI client ----------------------------------------------------------------


def _mock_client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_client_sends_shop_key_header_and_takes_suggested_amount() -> None:
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        body = json.loads(request.content)
        if body["amount"] == 110000:
            return httpx.Response(409, json={"error_code": "amount_busy", "suggested_amount": 110001})
        return httpx.Response(
            200,
            json={"payment_id": "p_1", "amount": 110001, "card_number": "8600 1234", "expires_at": "bad"},
        )

    with _shop():
        async with _mock_client(handler) as http:
            payment = await tolovapi.create_payment(110000, "lreq-5-1", client=http)
    assert payment.amount == 110001 and payment.payment_id == "p_1"
    assert len(calls) == 2
    assert calls[0].url.path == "/api/payment/create"
    assert calls[0].headers["X-Shop-Key"] == SHOP_KEY
    assert json.loads(calls[0].content) == {"shop_id": 77, "amount": 110000, "order_id": "lreq-5-1"}
    assert 290 < payment.expires_at - time.time() <= 300  # unreadable expiry: TolovAPI's 5 minutes


@pytest.mark.asyncio
async def test_client_reads_status_and_refuses_errors() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("payment_id") == "p_ok":
            assert request.url.params.get("shop_id") == SHOP_ID
            return httpx.Response(200, json={"status": "paid", "amount": 5000, "order_id": "o1", "test": True})
        return httpx.Response(401, json={"error_code": "bad_key"})

    with _shop():
        async with _mock_client(handler) as http:
            status = await tolovapi.payment_status("p_ok", client=http)
            with pytest.raises(tolovapi.TolovApiError):
                await tolovapi.payment_status("p_bad", client=http)
    assert status == tolovapi.TolovStatus("paid", 5000, "o1", True)


def test_expiry_formats() -> None:
    now = 1_800_000_000.0
    assert tolovapi._parse_expiry(now + 240, now) == now + 240
    assert tolovapi._parse_expiry((now + 240) * 1000, now) == now + 240
    assert tolovapi._parse_expiry(str(int(now + 120)), now) == now + 120
    assert tolovapi._parse_expiry(now + 86400, now) == now + 300  # implausible: fall back
    assert tolovapi._parse_expiry(None, now) == now + 300

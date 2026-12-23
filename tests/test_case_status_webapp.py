"""«Ishim holati» Mini App: a client sees only their own case, requests, payments and documents."""

import hashlib
import hmac
import json
import time
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import urlencode

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.main import app
from app.api.v1 import case_status as api
from app.bot import menu_sections
from app.bot.handlers.public import case_status as handler
from app.bot.handlers.public.commands import client_commands
from app.core.config import settings
from app.db.base import Base
from app.db.models.crm import CrmMatter
from app.db.models.lawyer_request import LawyerRequest
from app.db.models.transaction import Transaction
from app.db.models.user import User
from app.db.models.user_document import UserDocument
from app.db.session import get_db_session
from app.services import case_status_service as cs

# These tests are about other features; the terms-of-use gate has its own tests.
pytestmark = pytest.mark.usefixtures("consent_given")

CLIENT_TG = 7101
OTHER_TG = 7102
API = "/api/v1/webapp/case-status"


def make_init_data(user_id: int = CLIENT_TG, auth_date: int | None = None, token: str | None = None) -> str:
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
async def factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async def _override() -> AsyncIterator[AsyncSession]:
        async with maker() as session:
            yield session

    app.dependency_overrides[get_db_session] = _override
    yield maker
    app.dependency_overrides.pop(get_db_session, None)
    await engine.dispose()


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _seed(maker: async_sessionmaker[AsyncSession]) -> tuple[User, User, dict[str, int]]:
    """Two clients with cases, requests, payments and documents; returns ids of other's rows."""
    now = datetime.now(UTC)
    async with maker() as session:
        me = User(telegram_id=CLIENT_TG, full_name="Ali Valiyev", phone_number="+998901112233")
        other = User(telegram_id=OTHER_TG, full_name="Vali Aliyev", phone_number="+998907778899")
        session.add_all([me, other])
        await session.flush()
        session.add_all(
            [
                CrmMatter(
                    user_id=me.id,
                    title="Mehnat nizosi",
                    case_number="2-123/2026",
                    court="Yunusobod tuman sudi",
                    next_date=now + timedelta(days=3),
                    next_date_label="Sud majlisi",
                    notes="ICHKI: mijoz qarzdor",
                ),
                CrmMatter(user_id=me.id, title="Eski ish", status="closed", next_date=now - timedelta(days=30)),
                CrmMatter(user_id=me.id, title="Yaqin ish", next_date=now + timedelta(hours=1)),
                CrmMatter(user_id=other.id, title="BOSHQA MIJOZ ISHI", notes="maxfiy"),
                LawyerRequest(
                    user_id=me.id, region="Toshkent", summary="Ishdan bo'shatildim", contact_time="kechqurun",
                    status="accepted", lawyer_note="ICHKI izoh", handled_by="Advokat X",
                ),
                LawyerRequest(
                    user_id=other.id, region="Buxoro", summary="BOSHQA MUROJAAT", contact_time="ertalab",
                ),
                Transaction(
                    user_id=me.id, amount=Decimal("150000.00"), payment_method="tolovapi",
                    payment_status="completed", transaction_ref="lreq-1:SECRETREF",
                ),
                Transaction(user_id=other.id, amount=Decimal(999000), payment_method="click"),
                UserDocument(
                    user_id=me.id, direction="received", kind="generated", title="Da'vo arizasi",
                    file_name="dava.docx", telegram_file_id="FILE_ME",
                ),
            ]
        )
        other_doc = UserDocument(
            user_id=other.id, direction="received", kind="generated", title="Boshqa hujjat",
            file_name="b.docx", telegram_file_id="FILE_OTHER",
        )
        session.add(other_doc)
        await session.commit()
        return me, other, {"doc": other_doc.id}


# --- page ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_page_and_script_are_served_with_csp() -> None:
    async with _client() as client:
        page = await client.get(handler.WEBAPP_PATH)
        script = await client.get(f"{handler.WEBAPP_PATH}.js")
    assert page.status_code == 200 and "case-status.js" in page.text
    assert "default-src 'none'" in page.headers["content-security-policy"]
    assert script.status_code == 200 and "textContent" in script.text
    assert "innerHTML" not in script.text


@pytest.mark.asyncio
async def test_both_mini_apps_are_glass_on_the_telegram_theme() -> None:
    async with _client() as client:
        pages = [
            (await client.get(handler.WEBAPP_PATH)).text,
            (await client.get("/webapp/lawyer-request")).text,
        ]
        form_script = (await client.get("/webapp/lawyer-request.js")).text
    for page in pages:
        assert "--tg-theme-section-header-text-color" in page
        assert "prefers-color-scheme: dark" in page  # readable outside Telegram's theme too
        assert "backdrop-filter" in page and "data-scheme=\"dark\"" in page  # glass, light and dark
        assert "@supports not" in page  # solid cards where blur is not supported
    assert "MainButton" in form_script and "showProgress" in form_script


# --- who may read what -------------------------------------------------------------


@pytest.mark.asyncio
async def test_bad_or_old_signature_is_refused(factory: async_sessionmaker[AsyncSession]) -> None:
    await _seed(factory)
    async with _client() as client:
        forged = await client.post(API, data={"init_data": make_init_data(token="123:WRONG")})
        old = await client.post(API, data={"init_data": make_init_data(auth_date=int(time.time()) - 3 * 86400)})
        missing = await client.post(API, data={})
    assert forged.status_code == 401
    assert old.status_code == 401
    assert missing.status_code == 422


@pytest.mark.asyncio
async def test_unknown_telegram_user_gets_nothing(factory: async_sessionmaker[AsyncSession]) -> None:
    await _seed(factory)
    async with _client() as client:
        res = await client.post(API, data={"init_data": make_init_data(user_id=9999)})
    assert res.status_code == 200
    assert res.json() == cs.empty_overview("uz")


@pytest.mark.asyncio
async def test_client_sees_only_own_rows_and_no_internal_fields(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    await _seed(factory)
    async with _client() as client:
        res = await client.post(API, data={"init_data": make_init_data()})
    assert res.status_code == 200
    body = res.json()
    raw = res.text
    for leaked in ("BOSHQA", "maxfiy", "ICHKI", "Advokat X", "SECRETREF", "FILE_ME", "999000", "Vali"):
        assert leaked not in raw
    assert [m["title"] for m in body["matters"]] == ["Yaqin ish", "Mehnat nizosi", "Eski ish"]
    first = body["matters"][1]
    assert first["case_number"] == "2-123/2026" and first["status_label"] == "Ish yuritilmoqda"
    assert first["next_date_label"] == "Sud majlisi" and first["days_left"] in (2, 3, 4)
    closed = body["matters"][2]
    assert closed["status"] == "closed" and closed["next_date"] is None
    assert set(first) == {
        "title", "case_number", "court", "status", "status_label", "next_date", "next_date_label", "days_left",
    }
    assert [r["status_label"] for r in body["requests"]] == ["Qabul qilindi"]
    assert body["payments"] == [
        {
            "amount": 150000,
            "method_label": "Karta orqali",
            "status": "completed",
            "status_label": "To'langan",
            "date": body["payments"][0]["date"],
        }
    ]
    assert [d["title"] for d in body["documents"]] == ["Da'vo arizasi"]


@pytest.mark.asyncio
async def test_labels_follow_client_language(factory: async_sessionmaker[AsyncSession]) -> None:
    me, _other, _ids = await _seed(factory)
    async with factory() as session:
        user = await session.get(User, me.id)
        assert user is not None
        user.language = "ru"
        await session.commit()
    async with _client() as client:
        body = (await client.post(API, data={"init_data": make_init_data()})).json()
    assert body["lang"] == "ru"
    assert body["matters"][0]["status_label"] == "Дело ведётся"


def test_dates_are_tashkent_time() -> None:
    assert cs.format_local(datetime(2026, 12, 18, 5, 0, tzinfo=UTC)) == "18.12.2026, 10:00"
    assert cs.format_local(datetime(2026, 12, 17, 19, 0)) == "18.12.2026"  # noqa: DTZ001 - naive = UTC, midnight local
    assert cs.format_local(None) is None


# --- sending a document back to the chat ---------------------------------------------


@pytest.mark.asyncio
async def test_own_document_goes_to_own_chat(factory: async_sessionmaker[AsyncSession]) -> None:
    await _seed(factory)
    async with factory() as session:
        doc = (await session.execute(UserDocument.__table__.select().where(UserDocument.telegram_file_id == "FILE_ME"))).first()
    assert doc is not None
    bot = MagicMock(send_document=AsyncMock(), send_photo=AsyncMock())
    with patch.object(api, "bot", bot):
        async with _client() as client:
            res = await client.post(f"{API}/documents/{doc.id}/send", data={"init_data": make_init_data()})
    assert res.status_code == 200
    bot.send_document.assert_awaited_once_with(CLIENT_TG, "FILE_ME", caption="Da'vo arizasi")


@pytest.mark.asyncio
async def test_other_clients_document_is_not_found(factory: async_sessionmaker[AsyncSession]) -> None:
    _me, _other, ids = await _seed(factory)
    bot = MagicMock(send_document=AsyncMock(), send_photo=AsyncMock())
    with patch.object(api, "bot", bot):
        async with _client() as client:
            res = await client.post(f"{API}/documents/{ids['doc']}/send", data={"init_data": make_init_data()})
            unknown = await client.post(
                f"{API}/documents/{ids['doc']}/send", data={"init_data": make_init_data(user_id=9999)}
            )
    assert res.status_code == 404 and unknown.status_code == 404
    bot.send_document.assert_not_awaited()


@pytest.mark.asyncio
async def test_document_sends_are_rate_limited(factory: async_sessionmaker[AsyncSession]) -> None:
    await _seed(factory)
    async with factory() as session:
        doc = (await session.execute(UserDocument.__table__.select().where(UserDocument.telegram_file_id == "FILE_ME"))).first()
    assert doc is not None
    bot = MagicMock(send_document=AsyncMock(), send_photo=AsyncMock())
    with patch.object(api, "bot", bot):
        async with _client() as client:
            codes = [
                (await client.post(f"{API}/documents/{doc.id}/send", data={"init_data": make_init_data()})).status_code
                for _ in range(api._MAX_DOC_SENDS + 1)
            ]
    assert codes[:-1] == [200] * api._MAX_DOC_SENDS and codes[-1] == 429


# --- bot entry ---------------------------------------------------------------------


def _message() -> MagicMock:
    message = MagicMock()
    message.answer = AsyncMock()
    return message


@pytest.mark.asyncio
async def test_button_opens_mini_app_when_https_address_known(factory: async_sessionmaker[AsyncSession]) -> None:
    me, _other, _ids = await _seed(factory)
    message = _message()
    with patch.object(settings, "WEBAPP_URL", "https://yurist.example.app/"):
        async with factory() as session:
            await handler.handle_case_status(message, session, me)
    markup = message.answer.await_args.kwargs["reply_markup"]
    button = markup.inline_keyboard[0][0]
    assert button.web_app.url == "https://yurist.example.app/webapp/case-status"


@pytest.mark.asyncio
async def test_chat_fallback_lists_open_cases(
    factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    me, _other, _ids = await _seed(factory)
    async with factory() as session:
        session.add(CrmMatter(user_id=me.id, title="<b>Uy</b> nizosi"))
        await session.commit()
    monkeypatch.delenv("RAILWAY_PUBLIC_DOMAIN", raising=False)
    message = _message()
    with patch.object(settings, "WEBAPP_URL", ""):
        async with factory() as session:
            await handler.handle_case_status(message, session, me)
    text = message.answer.await_args.args[0]
    assert "Mehnat nizosi" in text and "Sud majlisi" in text
    assert "Eski ish" not in text and "BOSHQA" not in text
    assert "&lt;b&gt;Uy&lt;/b&gt; nizosi" in text


@pytest.mark.asyncio
async def test_chat_fallback_without_cases(factory: async_sessionmaker[AsyncSession]) -> None:
    async with factory() as session:
        user = User(telegram_id=7300, full_name="Yangi", phone_number="+998900000000")
        session.add(user)
        await session.commit()
        assert await handler.chat_summary(session, user, "uz") == handler.tr("none", "uz")


def test_section_is_off_for_clients_until_switched_on() -> None:
    section = menu_sections.SECTIONS_BY_KEY["case_status"]
    assert section.default_enabled is False and section.commands == ("holat",)
    menu_sections.apply_snapshot({}, set())
    assert "holat" not in [c for c, _ in client_commands("uz")]
    menu_sections.apply_snapshot({"case_status": True}, set())
    assert "holat" in [c for c, _ in client_commands("uz")]
    menu_sections.apply_snapshot({}, set())

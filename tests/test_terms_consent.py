"""Terms of use: consent log, the private-chat gate, the buttons, groups and Mini Apps."""

import io
import time
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.types import CallbackQuery, Chat, Message, SuccessfulPayment
from aiogram.types import User as TgUser
from aiogram.utils.web_app import WebAppInitData, WebAppUser
from docx import Document
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.api.v1 import case_status as case_status_api
from app.api.v1 import webapp as webapp_api
from app.bot import consent_texts as ct
from app.bot.handlers.public import consent as consent_handlers
from app.bot.handlers.public import group as group_handlers
from app.bot.middlewares.consent_middleware import ConsentMiddleware
from app.db.base import Base
from app.db.models.consent import UserConsent
from app.db.models.user import User
from app.services import consent_service
from app.services.consent_service import TERMS_VERSION, ConsentService, format_accepted_at

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [t for name, t in Base.metadata.tables.items() if name != "legal_chunks"]


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


async def _user(session: AsyncSession, tg: int = 11, phone: str | None = "+998901112233", lang: str = "uz") -> User:
    user = User(telegram_id=tg, full_name="Ali", phone_number=phone, language=lang)
    session.add(user)
    await session.commit()
    return user


def _message(text: str = "Salom", user_id: int = 11, chat_type: str = "private", **extra: Any) -> Message:
    return Message(
        message_id=1,
        date=datetime(2026, 12, 14, tzinfo=UTC),
        chat=Chat(id=user_id if chat_type == "private" else -100500, type=chat_type),
        from_user=TgUser(id=user_id, is_bot=False, first_name="Ali", language_code="uz"),
        text=text,
        **extra,
    )


def _callback(data: str, user_id: int = 11, chat_type: str = "private") -> CallbackQuery:
    return CallbackQuery(
        id="cb1",
        from_user=TgUser(id=user_id, is_bot=False, first_name="Ali", language_code="uz"),
        chat_instance="ci",
        data=data,
        message=_message("eski xabar", user_id=user_id, chat_type=chat_type),
    )


async def _run_gate(event: Message | CallbackQuery, data: dict[str, Any]) -> tuple[AsyncMock, AsyncMock, AsyncMock]:
    handler = AsyncMock(return_value="handled")
    with (
        patch.object(Message, "answer_document", new_callable=AsyncMock) as answer,
        patch.object(CallbackQuery, "answer", new_callable=AsyncMock) as cb_answer,
    ):
        await ConsentMiddleware()(handler, event, data)
    return handler, answer, cb_answer


# ---------------------------------------------------------------- consent log


async def test_log_decides_by_newest_answer_of_current_version(session: AsyncSession) -> None:
    user = await _user(session)
    assert await ConsentService.has_accepted(session, user) is False

    await ConsentService.decline(session, user, "uz")
    assert await ConsentService.has_accepted(session, user) is False

    await ConsentService.accept(session, user, "ru")
    assert await ConsentService.has_accepted(session, user) is True

    await ConsentService.withdraw(session, user, "ru")
    assert await ConsentService.has_accepted(session, user) is False

    history = await ConsentService.history(session, user.id)
    assert [(r.action, r.terms_version, r.telegram_id) for r in history] == [
        ("declined", TERMS_VERSION, 11),
        ("accepted", TERMS_VERSION, 11),
        ("withdrawn", TERMS_VERSION, 11),
    ]
    assert history[1].language == "ru"
    assert all(r.created_at is not None for r in history)


async def test_acceptance_of_an_older_version_does_not_count(session: AsyncSession) -> None:
    user = await _user(session)
    session.add(UserConsent(user_id=user.id, telegram_id=11, terms_version="2025-01-01", action="accepted"))
    await session.commit()
    assert await ConsentService.has_accepted(session, user) is False


async def test_cache_is_dropped_on_withdrawal(session: AsyncSession) -> None:
    user = await _user(session)
    await ConsentService.accept(session, user, "uz")
    assert await ConsentService.has_accepted(session, user) is True
    await ConsentService.withdraw(session, user, "uz")
    assert await ConsentService.has_accepted(session, user) is False
    assert user.id not in consent_service._accepted_until


def test_accepted_at_is_shown_in_tashkent_time() -> None:
    assert format_accepted_at(datetime(2026, 12, 14, 10, 0, tzinfo=UTC)) == "14.12.2026 15:00"
    assert format_accepted_at(datetime(2026, 12, 14, 19, 30)) == "15.12.2026 00:30"  # noqa: DTZ001


# ---------------------------------------------------------------- texts


@pytest.mark.parametrize("lang", ["uz", "ru"])
def test_texts_fit_telegram(lang: str) -> None:
    # The prompt is a document caption, which Telegram limits to 1024 characters.
    assert len(ct.PROMPT[lang]) < 1024
    assert ct.DOC_FILENAME[lang].endswith(".docx")
    assert set(ct.BUTTONS[lang]) == set(ct.BUTTONS["uz"])
    assert set(ct.MESSAGES[lang]) == set(ct.MESSAGES["uz"])


@pytest.mark.parametrize("lang", ["uz", "ru"])
def test_terms_docx_holds_the_whole_text(lang: str) -> None:
    doc = Document(io.BytesIO(consent_handlers.terms_docx(lang)))
    paragraphs = [p for p in doc.paragraphs if p.text]
    text = "\n".join(p.text for p in paragraphs)
    assert paragraphs[0].text == ct.DOC_TITLE[lang]
    assert "<b>" not in text and "</b>" not in text
    assert TERMS_VERSION in paragraphs[-1].text
    headings = [line for line in ct.FULL_TERMS[lang].splitlines() if line.startswith("<b>") and line.endswith("</b>")]
    bold = {p.text for p in paragraphs if p.runs and p.runs[0].bold}
    for heading in headings[1:]:  # the first heading is the chat title, replaced by DOC_TITLE
        assert heading.removeprefix("<b>").removesuffix("</b>") in bold


def test_consent_language_follows_choice_then_telegram() -> None:
    tg_ru = TgUser(id=1, is_bot=False, first_name="A", language_code="ru")
    tg_uz = TgUser(id=1, is_bot=False, first_name="A", language_code="uz")
    assert consent_handlers.consent_lang(User(telegram_id=1, phone_number="+1", language="uz"), tg_ru) == "uz"
    assert consent_handlers.consent_lang(User(telegram_id=1, phone_number="+1", language="ru"), tg_uz) == "ru"
    assert consent_handlers.consent_lang(User(telegram_id=1), tg_ru) == "ru"
    assert consent_handlers.consent_lang(User(telegram_id=1), tg_uz) == "uz"


def test_accept_button_carries_the_current_version() -> None:
    kb = consent_handlers.prompt_kb("uz")
    datas = [b.callback_data for row in kb.inline_keyboard for b in row]
    assert f"consent:accept:{TERMS_VERSION}" in datas
    assert "consent:decline" in datas and "consent:lang:ru" in datas
    # The full text comes as the file the prompt is attached to, so there is no separate button.
    assert not any(d and d.startswith("consent:full:") for d in datas)


# ---------------------------------------------------------------- private-chat gate


async def test_gate_shows_terms_instead_of_any_handler(session: AsyncSession) -> None:
    user = await _user(session)
    for text in ("/start", "/start ref_123", "Ishdan bo'shatishdi, nima qilay?", "⚙️ Sozlamalar", "/rozilik"):
        handler, answer, _ = await _run_gate(_message(text), {"session": session, "user": user})
        handler.assert_not_awaited()
        assert answer.await_args is not None
        assert answer.await_args.kwargs["caption"] == ct.PROMPT["uz"]
        assert answer.await_args.args[0].filename == ct.DOC_FILENAME["uz"]


async def test_gate_lets_accepted_users_through(session: AsyncSession) -> None:
    user = await _user(session)
    await ConsentService.accept(session, user, "uz")
    handler, answer, _ = await _run_gate(_message("/start"), {"session": session, "user": user})
    handler.assert_awaited_once()
    answer.assert_not_awaited()


async def test_gate_asks_again_after_withdrawal(session: AsyncSession) -> None:
    user = await _user(session)
    await ConsentService.accept(session, user, "uz")
    await ConsentService.withdraw(session, user, "uz")
    handler, answer, _ = await _run_gate(_message("Savol"), {"session": session, "user": user})
    handler.assert_not_awaited()
    answer.assert_awaited_once()


async def test_gate_refuses_other_buttons_but_not_consent_buttons(session: AsyncSession) -> None:
    user = await _user(session)
    handler, answer, cb_answer = await _run_gate(_callback("svc:1"), {"session": session, "user": user})
    handler.assert_not_awaited()
    assert cb_answer.await_args is not None and cb_answer.await_args.kwargs.get("show_alert") is True
    answer.assert_awaited_once()

    for data in (f"consent:accept:{TERMS_VERSION}", "consent:decline", "consent:full:uz", "consent:lang:ru"):
        handler, _, _ = await _run_gate(_callback(data), {"session": session, "user": user})
        handler.assert_awaited_once()


async def test_gate_leaves_groups_payments_and_business_chats_alone(session: AsyncSession) -> None:
    user = await _user(session)
    data = {"session": session, "user": user}

    handler, answer, _ = await _run_gate(_message("@YuristBot savol", chat_type="supergroup"), data)
    handler.assert_awaited_once()
    answer.assert_not_awaited()

    handler, _, _ = await _run_gate(_callback("grp:x", chat_type="group"), data)
    handler.assert_awaited_once()

    paid = _message(
        None,  # type: ignore[arg-type]
        successful_payment=SuccessfulPayment(
            currency="XTR", total_amount=10, invoice_payload="p", telegram_payment_charge_id="t",
            provider_payment_charge_id="p",
        ),
    )
    handler, _, _ = await _run_gate(paid, data)
    handler.assert_awaited_once()

    handler, _, _ = await _run_gate(_message("salom"), {**data, "is_business": True})
    handler.assert_awaited_once()


# ---------------------------------------------------------------- buttons


def _cb_mock(data: str, tg: int = 11) -> MagicMock:
    message = MagicMock(spec=Message)
    message.answer = AsyncMock()
    message.edit_reply_markup = AsyncMock()
    message.edit_text = AsyncMock()
    message.answer_document = AsyncMock()
    message.edit_media = AsyncMock()
    callback = MagicMock()
    callback.data = data
    callback.from_user = TgUser(id=tg, is_bot=False, first_name="Ali", language_code="uz")
    callback.message = message
    callback.answer = AsyncMock()
    return callback


async def test_accept_records_and_continues_to_language_and_phone(session: AsyncSession) -> None:
    user = await _user(session, phone=None)
    cb = _cb_mock(f"consent:accept:{TERMS_VERSION}")
    await consent_handlers.handle_accept(cb, session, user)

    rows = (await session.execute(select(UserConsent))).scalars().all()
    assert [(r.action, r.terms_version, r.user_id) for r in rows] == [("accepted", TERMS_VERSION, user.id)]
    sent = [c.args[0] for c in cb.message.answer.await_args_list]
    assert sent[0] == ct.MESSAGES["uz"]["accepted"]
    assert sent[1] == consent_handlers.START_GREETING
    cb.message.edit_reply_markup.assert_awaited_once()

    # A second tap does not add a second row.
    await consent_handlers.handle_accept(_cb_mock(f"consent:accept:{TERMS_VERSION}"), session, user)
    assert len((await session.execute(select(UserConsent))).scalars().all()) == 1


async def test_accept_sends_registered_users_to_the_main_menu(session: AsyncSession) -> None:
    user = await _user(session, lang="ru")
    cb = _cb_mock(f"consent:accept:{TERMS_VERSION}")
    await consent_handlers.handle_accept(cb, session, user)
    last = cb.message.answer.await_args_list[-1]
    assert "Здравствуйте" in last.args[0]
    assert last.kwargs["reply_markup"] is not None


async def test_stale_accept_button_records_nothing(session: AsyncSession) -> None:
    user = await _user(session)
    cb = _cb_mock("consent:accept:2020-01-01")
    await consent_handlers.handle_accept(cb, session, user)
    assert (await session.execute(select(UserConsent))).scalars().all() == []
    assert cb.answer.await_args is not None and cb.answer.await_args.kwargs.get("show_alert") is True
    assert cb.message.answer_document.await_args is not None
    assert cb.message.answer_document.await_args.kwargs["caption"] == ct.PROMPT["uz"]


async def test_decline_records_and_removes_the_menu(session: AsyncSession) -> None:
    user = await _user(session)
    cb = _cb_mock("consent:decline")
    await consent_handlers.handle_decline(cb, session, user)
    row = (await session.execute(select(UserConsent))).scalar_one()
    assert row.action == "declined"
    assert cb.message.answer.await_args is not None
    assert cb.message.answer.await_args.args[0] == ct.MESSAGES["uz"]["declined"]
    assert cb.message.answer.await_args.kwargs["reply_markup"].remove_keyboard is True


async def test_old_full_terms_button_sends_the_file_with_answer_buttons() -> None:
    cb = _cb_mock("consent:full:ru")
    await consent_handlers.handle_full_terms(cb)
    cb.message.answer.assert_not_awaited()
    call = cb.message.answer_document.await_args
    assert call is not None
    assert call.args[0].filename == ct.DOC_FILENAME["ru"]
    assert call.kwargs["reply_markup"] is not None


async def test_rozilik_read_button_sends_the_file_without_buttons() -> None:
    cb = _cb_mock("consent:read:uz")
    await consent_handlers.handle_read_terms(cb)
    cb.message.answer.assert_not_awaited()
    call = cb.message.answer_document.await_args
    assert call is not None and call.args[0].filename == ct.DOC_FILENAME["uz"]
    assert "reply_markup" not in call.kwargs


async def test_language_button_swaps_the_file_and_caption() -> None:
    cb = _cb_mock("consent:lang:ru")
    await consent_handlers.handle_switch_language(cb)
    call = cb.message.edit_media.await_args
    assert call is not None
    media = call.args[0]
    assert media.caption == ct.PROMPT["ru"] and media.media.filename == ct.DOC_FILENAME["ru"]
    assert call.kwargs["reply_markup"] is not None


async def test_rozilik_shows_status_and_withdrawal_stops_the_bot(session: AsyncSession) -> None:
    user = await _user(session)
    await ConsentService.accept(session, user, "uz")

    message = MagicMock(spec=Message)
    message.answer = AsyncMock()
    message.from_user = TgUser(id=11, is_bot=False, first_name="Ali")
    await consent_handlers.handle_consent_status(message, session, user)
    assert message.answer.await_args is not None and TERMS_VERSION in message.answer.await_args.args[0]

    await consent_handlers.handle_withdraw(_cb_mock("consent:withdraw_yes"), session, user)
    rows = (await session.execute(select(UserConsent).order_by(UserConsent.id))).scalars().all()
    assert [r.action for r in rows] == ["accepted", "withdrawn"]
    assert await ConsentService.has_accepted(session, user) is False


# ---------------------------------------------------------------- groups and Mini Apps


async def test_group_answers_wait_for_consent(session: AsyncSession) -> None:
    user = await _user(session)
    message = MagicMock()
    message.text = "@YuristBot ishdan bo'shatish qonuniymi?"
    message.chat = SimpleNamespace(id=-100123, title="Guruh", type="supergroup")
    message.from_user = SimpleNamespace(id=11)
    message.reply_to_message = None
    message.reply = AsyncMock()
    bot = MagicMock()
    bot.me = AsyncMock(return_value=SimpleNamespace(id=999, username="YuristBot"))
    bot.send_chat_action = AsyncMock()

    await group_handlers.on_group_text(message, session, bot, user)
    assert message.reply.await_args is not None
    assert message.reply.await_args.args[0] == ct.MESSAGES["uz"]["group"]


def _init_data(tg: int = 11) -> WebAppInitData:
    return WebAppInitData(
        user=WebAppUser(id=tg, first_name="Ali"), auth_date=datetime.fromtimestamp(time.time(), tz=UTC), hash="x"
    )


async def test_mini_apps_need_consent(session: AsyncSession) -> None:
    user = await _user(session)

    with pytest.raises(HTTPException) as err:
        await webapp_api._client(session, _init_data())
    assert err.value.status_code == 403 and err.value.detail == "consent_required"
    # A payment already made can still be checked.
    assert (await webapp_api._client(session, _init_data(), require_consent=False)).id == user.id
    assert await case_status_api._user_for(session, 11) is None

    await ConsentService.accept(session, user, "uz")
    assert (await webapp_api._client(session, _init_data())).id == user.id
    found = await case_status_api._user_for(session, 11)
    assert found is not None and found.id == user.id

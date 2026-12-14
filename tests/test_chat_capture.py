"""Every private-chat message reaches the CRM: client messages of any kind, button presses,
edits, bot replies and staff answers delivered to a client, without duplicates."""

from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.methods import EditMessageText, SendMessage, SendPhoto
from aiogram.types import (
    CallbackQuery,
    Chat,
    Contact,
    Document,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Location,
    Message,
    PhotoSize,
    Sticker,
    TelegramObject,
    Voice,
    WebAppData,
)
from aiogram.types import User as TgUser
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot.handlers.public import edited_messages
from app.bot.middlewares.chat_capture_middleware import (
    ChatCaptureMiddleware,
    ChatCaptureRequestMiddleware,
)
from app.bot.middlewares.consent_middleware import ConsentMiddleware
from app.db.base import Base
from app.db.models.chat_message import ChatMessage
from app.db.models.user import User
from app.services import chat_capture
from app.services.chat_service import ChatService
from app.services.consent_service import ConsentService

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [t for name, t in Base.metadata.tables.items() if name != "legal_chunks"]
NOW = datetime(2026, 12, 14, tzinfo=UTC)


@pytest.fixture
async def session(monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[AsyncSession, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    monkeypatch.setattr(chat_capture, "session_factory", SessionLocal)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


async def _user(session: AsyncSession, tg: int = 11, lead_status: str = "new") -> User:
    user = User(telegram_id=tg, full_name="Ali", phone_number="+998901112233", lead_status=lead_status)
    session.add(user)
    await session.commit()
    return user


def _tg(user_id: int = 11) -> TgUser:
    return TgUser(id=user_id, is_bot=False, first_name="Ali")


def _message(user_id: int = 11, message_id: int = 1, **content: Any) -> Message:
    if not content:
        content = {"text": "Salom"}
    return Message(
        message_id=message_id,
        date=NOW,
        chat=Chat(id=user_id, type="private"),
        from_user=_tg(user_id),
        **content,
    )


def _bot_reply(chat_id: int, text: str, message_id: int = 100, **extra: Any) -> Message:
    return Message(
        message_id=message_id,
        date=NOW,
        chat=Chat(id=chat_id, type="private"),
        from_user=TgUser(id=999, is_bot=True, first_name="Yurist"),
        text=text,
        **extra,
    )


async def _rows(session: AsyncSession, user: User) -> list[ChatMessage]:
    result = await session.execute(
        select(ChatMessage)
        .where(ChatMessage.user_id == user.id)
        .order_by(ChatMessage.id)
        .execution_options(populate_existing=True)
    )
    return list(result.scalars().all())


async def _send(method: Any, result: Any) -> None:
    """Pass one Bot API call through the request middleware, as aiogram does."""
    make_request = AsyncMock(return_value=result)  # aiogram sessions return the result itself
    await ChatCaptureRequestMiddleware()(make_request, MagicMock(), method)


# ------------------------------------------------------------ describing messages


def test_every_kind_of_client_message_gets_readable_text() -> None:
    describe = chat_capture.describe_message
    photo = _message(photo=[PhotoSize(file_id="small", file_unique_id="s", width=1, height=1),
                            PhotoSize(file_id="big", file_unique_id="b", width=9, height=9)],
                     caption="Shartnoma")
    assert describe(photo) == ("photo", "[📷 Rasm]\nShartnoma", "big")
    doc = _message(document=Document(file_id="d1", file_unique_id="d", file_name="ariza.pdf"))
    assert describe(doc) == ("document", "[📄 Hujjat: ariza.pdf]", "d1")
    voice = _message(voice=Voice(file_id="v1", file_unique_id="v", duration=3))
    assert describe(voice) == ("voice", "[🎤 Ovozli xabar]", "v1")
    sticker = _message(sticker=Sticker(file_id="st", file_unique_id="st", type="regular",
                                       width=1, height=1, is_animated=False, is_video=False,
                                       emoji="👍"))
    assert describe(sticker) == ("sticker", "[Stiker 👍]", None)
    contact = _message(contact=Contact(phone_number="+998901112233", first_name="Ali"))
    assert describe(contact) == ("contact", "[📱 Kontakt: Ali +998901112233]", None)
    location = _message(location=Location(latitude=41.311081, longitude=69.240562))
    assert describe(location)[0] == "location"
    webapp = _message(web_app_data=WebAppData(data='{"ish": 5}', button_text="Ochish"))
    assert describe(webapp) == ("webapp", '[🧩 Mini App: {"ish": 5}]', None)


def test_button_press_uses_the_button_label() -> None:
    markup = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🚨 Favqulodda", callback_data="hl:1")]]
    )
    callback = CallbackQuery(
        id="c", from_user=_tg(), chat_instance="ci", data="hl:1",
        message=_message(text="Bo'limni tanlang", reply_markup=markup),
    )
    assert chat_capture.describe_callback(callback) == "🔘 🚨 Favqulodda"


# ------------------------------------------------------------ incoming messages


async def test_message_of_a_section_that_never_logs_is_saved(session: AsyncSession) -> None:
    user = await _user(session)
    handler = AsyncMock(return_value=None)  # e.g. «Sudlar» handler: sends, logs nothing
    await ChatCaptureMiddleware()(handler, _message(text="⚖️ Sudlar"), {"user": user})

    rows = await _rows(session, user)
    assert [(r.sender_type, r.message_type, r.text) for r in rows] == [("user", "text", "⚖️ Sudlar")]
    assert rows[0].telegram_message_id == 1
    handler.assert_awaited_once()


async def test_message_is_saved_even_when_the_handler_fails(session: AsyncSession) -> None:
    user = await _user(session)
    handler = AsyncMock(side_effect=RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        await ChatCaptureMiddleware()(handler, _message(text="Yordam kerak"), {"user": user})
    assert [r.text for r in await _rows(session, user)] == ["Yordam kerak"]


async def test_photo_is_saved_with_its_file(session: AsyncSession) -> None:
    user = await _user(session)
    photo = [PhotoSize(file_id="ph1", file_unique_id="p", width=5, height=5)]
    await ChatCaptureMiddleware()(AsyncMock(), _message(photo=photo), {"user": user})
    rows = await _rows(session, user)
    assert (rows[0].message_type, rows[0].media_url, rows[0].text) == ("photo", "ph1", "[📷 Rasm]")


async def test_handler_that_logs_the_same_message_does_not_duplicate_it(
    session: AsyncSession,
) -> None:
    user = await _user(session)

    async def receipt_handler(event: TelegramObject, data: dict[str, Any]) -> None:
        # the payment flow logs the photo with its own wording, as before
        await ChatService.log_message(
            session=session, user_id=user.id, telegram_id=user.telegram_id, sender_type="user",
            text="[To'lov cheki skrinshoti yuklandi]", message_type="photo",
            telegram_message_id=1, media_url="ph1",
        )

    photo = [PhotoSize(file_id="ph1", file_unique_id="p", width=5, height=5)]
    await ChatCaptureMiddleware()(receipt_handler, _message(photo=photo), {"user": user})

    rows = await _rows(session, user)
    assert len(rows) == 1
    assert (rows[0].text, rows[0].message_type, rows[0].media_url) == (
        "[To'lov cheki skrinshoti yuklandi]", "photo", "ph1"
    )


async def test_button_press_is_saved(session: AsyncSession) -> None:
    user = await _user(session)
    markup = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Ha, roziman", callback_data="ok:1")]]
    )
    callback = CallbackQuery(
        id="c", from_user=_tg(), chat_instance="ci", data="ok:1",
        message=_message(text="Tasdiqlaysizmi?", reply_markup=markup),
    )
    await ChatCaptureMiddleware()(AsyncMock(), callback, {"user": user})
    rows = await _rows(session, user)
    assert [(r.message_type, r.text) for r in rows] == [("button", "🔘 Ha, roziman")]


async def test_groups_and_business_chats_are_left_to_their_own_logging(
    session: AsyncSession,
) -> None:
    user = await _user(session)
    group = Message(message_id=1, date=NOW, chat=Chat(id=-100, type="supergroup"),
                    from_user=_tg(), text="salom")
    await ChatCaptureMiddleware()(AsyncMock(), group, {"user": user})
    business = _message(text="salom", business_connection_id="bc1")
    await ChatCaptureMiddleware()(AsyncMock(), business, {"user": user})
    assert await _rows(session, user) == []


async def test_nothing_is_saved_before_the_terms_are_accepted(session: AsyncSession) -> None:
    user = await _user(session)
    capture = ChatCaptureMiddleware()

    async def inner(event: TelegramObject, data: dict[str, Any]) -> Any:
        return await capture(AsyncMock(), event, data)

    with patch.object(Message, "answer_document", new_callable=AsyncMock):
        await ConsentMiddleware()(inner, _message(text="Salom"), {"user": user, "session": session})
    assert await _rows(session, user) == []


# ------------------------------------------------------------ bot replies


async def test_bot_reply_of_any_section_is_saved_after_the_client_message(
    session: AsyncSession,
) -> None:
    user = await _user(session)

    async def handler(event: TelegramObject, data: dict[str, Any]) -> None:
        await _send(SendMessage(chat_id=11, text="<b>Sudlar</b> ro'yxati"),
                    _bot_reply(11, "Sudlar ro'yxati"))

    await ChatCaptureMiddleware()(handler, _message(text="⚖️ Sudlar"), {"user": user})
    rows = await _rows(session, user)
    assert [(r.sender_type, r.text) for r in rows] == [
        ("user", "⚖️ Sudlar"), ("bot", "Sudlar ro'yxati")
    ]
    assert rows[1].telegram_message_id == 100


async def test_reply_logged_after_sending_is_not_duplicated(session: AsyncSession) -> None:
    user = await _user(session)
    welcome = "Assalomu alaykum, <b>Ali</b>!\nSavolingizni yozing"

    async def start_handler(event: TelegramObject, data: dict[str, Any]) -> None:
        await _send(SendMessage(chat_id=11, text=welcome),
                    _bot_reply(11, "Assalomu alaykum, Ali!\nSavolingizni yozing"))
        await ChatService.log_message(session, user.id, user.telegram_id, "bot", welcome)

    await ChatCaptureMiddleware()(start_handler, _message(text="/start"), {"user": user})
    rows = await _rows(session, user)
    assert [r.sender_type for r in rows] == ["user", "bot"]
    assert rows[1].text == welcome


async def test_reply_logged_before_sending_is_not_duplicated(session: AsyncSession) -> None:
    user = await _user(session)

    async def handler(event: TelegramObject, data: dict[str, Any]) -> None:
        await ChatService.log_message(session, user.id, user.telegram_id, "bot", "Javob &amp; izoh")
        await _send(SendMessage(chat_id=11, text="Javob &amp; izoh"), _bot_reply(11, "Javob & izoh"))

    await ChatCaptureMiddleware()(handler, _message(text="Savol"), {"user": user})
    assert [r.sender_type for r in await _rows(session, user)] == ["user", "bot"]


async def test_bot_photo_and_section_opened_by_button_edit_are_saved(
    session: AsyncSession,
) -> None:
    user = await _user(session)

    async def handler(event: TelegramObject, data: dict[str, Any]) -> None:
        await _send(EditMessageText(chat_id=11, message_id=5, text="102 — Tez yordam"),
                    _bot_reply(11, "102 — Tez yordam", message_id=5))
        photo = [PhotoSize(file_id="bp", file_unique_id="bp", width=1, height=1)]
        reply = Message(message_id=6, date=NOW, chat=Chat(id=11, type="private"),
                        from_user=TgUser(id=999, is_bot=True, first_name="Y"), photo=photo)
        await _send(SendPhoto(chat_id=11, photo="bp"), reply)

    callback = CallbackQuery(id="c", from_user=_tg(), chat_instance="ci", data="hl:1",
                             message=_message(text="Bo'limlar"))
    await ChatCaptureMiddleware()(handler, callback, {"user": user})
    rows = await _rows(session, user)
    assert [(r.sender_type, r.message_type) for r in rows] == [
        ("user", "button"), ("bot", "text"), ("bot", "photo")
    ]


async def test_staff_answer_delivered_to_a_client_is_saved_in_the_clients_dialog(
    session: AsyncSession,
) -> None:
    lawyer = await _user(session, tg=500, lead_status="lawyer")
    client = await _user(session, tg=11)

    async def review_fix_handler(event: TelegramObject, data: dict[str, Any]) -> None:
        await _send(SendMessage(chat_id=11, text="Tuzatilgan javob"), _bot_reply(11, "Tuzatilgan javob"))
        await _send(SendMessage(chat_id=500, text="Yuborildi"), _bot_reply(500, "Yuborildi"))

    await ChatCaptureMiddleware()(
        review_fix_handler, _message(user_id=500, text="To'g'ri javob"), {"user": lawyer}
    )
    assert [(r.sender_type, r.text) for r in await _rows(session, client)] == [
        ("lawyer", "Tuzatilgan javob")
    ]
    assert [(r.sender_type, r.text) for r in await _rows(session, lawyer)] == [
        ("user", "To'g'ri javob"), ("bot", "Yuborildi")
    ]


async def test_sends_outside_a_client_update_are_not_captured(session: AsyncSession) -> None:
    user = await _user(session)
    await _send(SendMessage(chat_id=11, text="Bilasizmi?"), _bot_reply(11, "Bilasizmi?"))
    assert await _rows(session, user) == []


async def test_log_message_outside_an_update_still_inserts(session: AsyncSession) -> None:
    user = await _user(session)
    await ChatService.log_message(session, user.id, user.telegram_id, "lawyer", "CRM javobi")
    await ChatService.log_message(session, user.id, user.telegram_id, "lawyer", "CRM javobi")
    assert len(await _rows(session, user)) == 2


# ------------------------------------------------------------ edited messages


async def test_client_edit_is_saved_as_a_new_line(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await _user(session)
    monkeypatch.setattr(ConsentService, "has_accepted", AsyncMock(return_value=True))
    await edited_messages.handle_edited_message(
        _message(text="Aliment 2 farzandga", edit_date=1), session, user
    )
    assert [r.text for r in await _rows(session, user)] == ["✏️ Tahrirlandi:\nAliment 2 farzandga"]


async def test_edit_before_consent_is_not_saved(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await _user(session)
    monkeypatch.setattr(ConsentService, "has_accepted", AsyncMock(return_value=False))
    await edited_messages.handle_edited_message(_message(text="x"), session, user)
    assert await _rows(session, user) == []


# ------------------------------------------------------------ what the CRM shows


async def test_long_dialog_shows_the_newest_messages(session: AsyncSession) -> None:
    user = await _user(session)
    for i in range(10):
        session.add(ChatMessage(user_id=user.id, telegram_id=11, text=f"m{i}",
                                created_at=NOW + timedelta(minutes=i)))
    await session.commit()
    messages = await ChatService.get_conversation(session, user.id, limit=3)
    assert [m.text for m in messages] == ["m7", "m8", "m9"]


async def test_dialog_list_is_ordered_by_latest_message_not_sign_up(
    session: AsyncSession,
) -> None:
    old_client = User(telegram_id=1, full_name="Eski", created_at=NOW - timedelta(days=30))
    new_clients = [
        User(telegram_id=100 + i, full_name=f"Yangi {i}", created_at=NOW - timedelta(days=1))
        for i in range(3)
    ]
    session.add_all([old_client, *new_clients])
    await session.commit()
    session.add(ChatMessage(user_id=old_client.id, telegram_id=1, text="Bugungi savol",
                            created_at=NOW))
    await session.commit()

    dialogs = await ChatService.get_dialogs_list(session, limit=2)
    assert dialogs[0]["full_name"] == "Eski"
    assert dialogs[0]["last_message"] == "Bugungi savol"


# ------------------------------------------------------------ through aiogram itself


async def test_full_aiogram_chain_saves_message_and_reply(session: AsyncSession) -> None:
    """Real Dispatcher + Bot: consent gate, capture middleware and the Bot API middleware."""
    from aiogram import Bot, Dispatcher, Router
    from aiogram.types import Update

    user = await _user(session)
    bot = Bot(token="42:TEST")
    bot.session.middleware(ChatCaptureRequestMiddleware())
    sent: list[Any] = []

    async def fake_request(bot: Bot, method: Any, timeout: int | None = None) -> Any:
        sent.append(method)
        return _bot_reply(11, "102 — Politsiya")

    dp = Dispatcher()

    async def inject(handler: Any, event: Any, data: dict[str, Any]) -> Any:
        data["user"], data["session"] = user, session
        return await handler(event, data)

    dp.update.outer_middleware(inject)
    dp.message.outer_middleware(ConsentMiddleware())
    dp.message.outer_middleware(ChatCaptureMiddleware())
    router = Router()

    @router.message()
    async def helplines(message: Message) -> None:
        await message.answer("<b>102</b> — Politsiya")

    dp.include_router(router)
    with (
        patch.object(ConsentService, "has_accepted", AsyncMock(return_value=True)),
        patch.object(bot.session, "make_request", fake_request),
    ):
        await dp.feed_update(bot, Update(update_id=1, message=_message(text="☎️ Ishonch telefonlari")))
    await bot.session.close()

    assert len(sent) == 1
    assert [(r.sender_type, r.text) for r in await _rows(session, user)] == [
        ("user", "☎️ Ishonch telefonlari"), ("bot", "102 — Politsiya")
    ]

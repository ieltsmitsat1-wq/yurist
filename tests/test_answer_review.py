"""«✅ Yurist tekshirsin»: client request -> staff card -> approve or fix -> client notified."""

from unittest.mock import AsyncMock, MagicMock, patch

from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot import menu_sections
from app.bot.handlers.public import answer_review as rev
from app.db.models.inquiry import Inquiry, InquiryStatus

CLIENT_TG = 10
LAWYER_TG = 500


def _inquiry(status: str = InquiryStatus.ANSWERED.value) -> Inquiry:
    inquiry = Inquiry(user_id=7, question_text="Ishdan bo'shatishdi", final_response="AI <javob>", status=status)
    inquiry.id = 42
    return inquiry


def _user() -> MagicMock:
    return MagicMock(id=7, telegram_id=CLIENT_TG, language="uz", full_name="Ali")


def _session(inquiry: Inquiry | None, client: MagicMock | None = None) -> AsyncMock:
    session = AsyncMock()
    session.get = AsyncMock(side_effect=lambda model, _id: inquiry if model is Inquiry else client)
    return session


def _callback(data: str, from_id: int = CLIENT_TG) -> MagicMock:
    callback = MagicMock()
    callback.data = data
    callback.from_user.id = from_id
    callback.from_user.full_name = "Yurist"
    callback.answer = AsyncMock()
    callback.message = MagicMock(spec=Message)
    callback.message.answer = AsyncMock()
    callback.message.edit_reply_markup = AsyncMock()
    callback.message.reply = AsyncMock()
    return callback


def _bot() -> MagicMock:
    bot = MagicMock()
    bot.id = 1
    bot.send_message = AsyncMock()
    return bot


def test_button_hidden_while_lawyer_section_is_closed() -> None:
    menu_sections.apply_snapshot({}, set())
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text="x", callback_data="x")]])
    assert rev.with_review_button(kb, 42, "uz") is kb
    menu_sections.apply_snapshot({"lawyer": True}, set())
    try:
        result = rev.with_review_button(kb, 42, "uz")
        assert result is not None
        assert [r[0].callback_data for r in result.inline_keyboard] == ["x", "rev:req:42"]
        assert rev.with_review_button(None, 42, "ru") is not None
    finally:
        menu_sections.apply_snapshot({}, set())


async def test_client_request_sends_escaped_card_and_marks_reviewing() -> None:
    inquiry, bot = _inquiry(), _bot()
    session = _session(inquiry)
    with (
        patch.object(rev.AccessService, "get_active_group_ids", AsyncMock(return_value=[-100])),
    ):
        await rev.handle_review_request(_callback("rev:req:42"), session, bot, user=_user())
    assert inquiry.status == InquiryStatus.REVIEWING.value
    chat_id, card = bot.send_message.call_args[0]
    assert chat_id == -100
    assert "AI &lt;javob&gt;" in card


async def test_client_cannot_request_someone_elses_answer() -> None:
    inquiry, bot = _inquiry(), _bot()
    other = MagicMock(id=99, language="uz")
    callback = _callback("rev:req:42")
    await rev.handle_review_request(callback, _session(inquiry), bot, user=other)
    assert inquiry.status == InquiryStatus.ANSWERED.value
    bot.send_message.assert_not_called()


async def test_lawyer_approves_and_client_is_told() -> None:
    inquiry, bot = _inquiry(InquiryStatus.REVIEWING.value), _bot()
    with patch.object(rev.AccessService, "is_staff", AsyncMock(return_value=True)):
        await rev.handle_review_ok(_callback("rev:ok:42", LAWYER_TG), _session(inquiry, _user()), bot)
    assert inquiry.status == InquiryStatus.APPROVED.value
    assert inquiry.lawyer_id == LAWYER_TG
    assert inquiry.final_response == "AI <javob>"
    client_id, text = bot.send_message.call_args[0]
    assert client_id == CLIENT_TG
    assert "tasdiqladi" in text


async def test_non_staff_cannot_approve() -> None:
    inquiry, bot = _inquiry(InquiryStatus.REVIEWING.value), _bot()
    with patch.object(rev.AccessService, "is_staff", AsyncMock(return_value=False)):
        await rev.handle_review_ok(_callback("rev:ok:42", 777), _session(inquiry), bot)
    assert inquiry.status == InquiryStatus.REVIEWING.value


async def test_lawyer_fix_goes_through_private_chat() -> None:
    inquiry, bot = _inquiry(InquiryStatus.REVIEWING.value), _bot()
    storage = MemoryStorage()
    group_state = FSMContext(storage=storage, key=StorageKey(bot_id=1, chat_id=-100, user_id=LAWYER_TG))
    session = _session(inquiry, _user())
    with patch.object(rev.AccessService, "is_staff", AsyncMock(return_value=True)):
        await rev.handle_review_fix(_callback("rev:fix:42", LAWYER_TG), session, bot, group_state)
        private = FSMContext(storage=storage, key=StorageKey(bot_id=1, chat_id=LAWYER_TG, user_id=LAWYER_TG))
        assert await private.get_state() == rev.AnswerReviewStates.waiting_fix.state

        message = MagicMock()
        message.text = "To'g'ri javob <b>"
        message.from_user.id = LAWYER_TG
        message.answer = AsyncMock()
        await rev.handle_review_fix_text(message, private, session, bot)

    assert inquiry.status == InquiryStatus.APPROVED.value
    assert inquiry.final_response == "To'g'ri javob <b>"
    client_id, text = bot.send_message.call_args[0]
    assert client_id == CLIENT_TG
    assert "To'g'ri javob &lt;b&gt;" in text
    assert await private.get_state() is None

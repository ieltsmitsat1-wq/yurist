"""«✅ Yurist tekshirsin»: client request -> staff card -> approve or fix -> client notified."""

from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

from aiogram.exceptions import TelegramForbiddenError, TelegramMigrateToChat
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


@contextmanager
def _team(groups: list[int], lawyers: set[int] = frozenset(), admins: set[int] = frozenset()):  # type: ignore[assignment]
    with (
        patch.object(rev.AccessService, "get_active_group_ids", AsyncMock(return_value=list(groups))),
        patch.object(rev.AccessService, "get_active_lawyer_ids", AsyncMock(return_value=set(lawyers))),
        patch.object(rev.AccessService, "get_active_admin_ids", AsyncMock(return_value=set(admins))),
    ):
        yield


def _forbidden() -> TelegramForbiddenError:
    return TelegramForbiddenError(method=MagicMock(), message="bot was kicked")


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
    with _team([-100], {LAWYER_TG}):
        await rev.handle_review_request(_callback("rev:req:42"), session, bot, user=_user())
    assert inquiry.status == InquiryStatus.REVIEWING.value
    chat_id, card = bot.send_message.call_args[0]
    assert chat_id == -100
    assert "AI &lt;javob&gt;" in card


async def test_unreachable_group_falls_back_to_lawyer() -> None:
    inquiry, bot = _inquiry(), _bot()

    async def send(chat_id, *_a, **_k):
        if chat_id == -100:
            raise _forbidden()

    bot.send_message = AsyncMock(side_effect=send)
    callback = _callback("rev:req:42")
    with _team([-100], {LAWYER_TG}):
        await rev.handle_review_request(callback, _session(inquiry), bot, user=_user())
    assert [c.args[0] for c in bot.send_message.call_args_list] == [-100, LAWYER_TG]
    assert inquiry.status == InquiryStatus.REVIEWING.value
    callback.message.answer.assert_awaited_once()


async def test_group_reached_so_lawyers_are_not_messaged_twice() -> None:
    inquiry, bot = _inquiry(), _bot()
    with _team([-100], {LAWYER_TG}, {900}):
        await rev.handle_review_request(_callback("rev:req:42"), _session(inquiry), bot, user=_user())
    assert [c.args[0] for c in bot.send_message.call_args_list] == [-100]


async def test_no_group_no_lawyer_goes_to_admins() -> None:
    inquiry, bot = _inquiry(), _bot()
    with _team([], set(), {900}):
        await rev.handle_review_request(_callback("rev:req:42"), _session(inquiry), bot, user=_user())
    assert [c.args[0] for c in bot.send_message.call_args_list] == [900]
    assert inquiry.status == InquiryStatus.REVIEWING.value


async def test_migrated_group_gets_card_and_row_is_updated() -> None:
    inquiry, bot = _inquiry(), _bot()

    async def send(chat_id, *_a, **_k):
        if chat_id == -100:
            raise TelegramMigrateToChat(method=MagicMock(), message="migrated", migrate_to_chat_id=-1009)

    bot.send_message = AsyncMock(side_effect=send)
    session = _session(inquiry)
    row = rev.SystemAccess(telegram_id=-100, role="group", name="Jamoa", is_active=True)
    result = MagicMock()
    result.scalars.return_value.all.return_value = [row]
    session.execute = AsyncMock(return_value=result)
    with _team([-100], {LAWYER_TG}):
        await rev.handle_review_request(_callback("rev:req:42"), session, bot, user=_user())
    assert [c.args[0] for c in bot.send_message.call_args_list] == [-100, -1009]
    assert row.telegram_id == -1009
    assert inquiry.status == InquiryStatus.REVIEWING.value


async def test_nobody_reachable_shows_alert_and_keeps_status() -> None:
    inquiry, bot = _inquiry(), _bot()
    bot.send_message = AsyncMock(side_effect=_forbidden())
    callback = _callback("rev:req:42")
    with _team([-100], {LAWYER_TG}, {900}):
        await rev.handle_review_request(callback, _session(inquiry), bot, user=_user())
    assert bot.send_message.await_count == 3
    assert inquiry.status == InquiryStatus.ANSWERED.value
    callback.answer.assert_awaited_once_with(rev.tr("no_staff", "uz"), show_alert=True)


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

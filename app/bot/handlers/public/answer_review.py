"""«✅ Yurist tekshirsin»: the client asks a lawyer to check an AI answer.

The button sits under AI legal answers. The answer goes to the staff chats; a lawyer
approves it or writes a corrected one in a private chat with the bot. The client is told
the result. Approved answers become examples for future AI answers (inquiry status
``approved``, see InquiryService.get_approved_response_examples).
"""

import html
import logging
from datetime import UTC, datetime

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramMigrateToChat
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.menu_sections import is_visible
from app.bot.states import AnswerReviewStates
from app.db.models.inquiry import Inquiry, InquiryStatus
from app.db.models.system_access import SystemAccess
from app.db.models.user import User
from app.services.access_service import AccessService

logger = logging.getLogger(__name__)

router = Router(name="answer_review_router")

MAX_QUESTION_CHARS = 700
MAX_ANSWER_CHARS = 2500
MAX_FIX_CHARS = 3500

TEXTS: dict[str, dict[str, str]] = {
    "btn": {"uz": "✅ Yurist tekshirsin", "ru": "✅ Пусть проверит юрист"},
    "sent": {
        "uz": "📨 Javob huquqshunosga tekshirish uchun yuborildi. Natijani shu yerga yozamiz.",
        "ru": "📨 Ответ отправлен юристу на проверку. Результат пришлём сюда.",
    },
    "already_sent": {
        "uz": "Bu javob allaqachon huquqshunosga yuborilgan.",
        "ru": "Этот ответ уже отправлен юристу.",
    },
    "already_done": {
        "uz": "Bu javobni huquqshunos allaqachon tekshirgan.",
        "ru": "Этот ответ юрист уже проверил.",
    },
    "not_found": {"uz": "Javob topilmadi.", "ru": "Ответ не найден."},
    "no_staff": {
        "uz": "Hozir huquqshunoslar mavjud emas. Birozdan so'ng qayta urinib ko'ring.",
        "ru": "Сейчас нет доступных юристов. Попробуйте чуть позже.",
    },
    "approved": {
        "uz": "✅ <b>Huquqshunos javobni tekshirdi va tasdiqladi.</b>\n\n<i>Savol: {question}</i>",
        "ru": "✅ <b>Юрист проверил и подтвердил ответ.</b>\n\n<i>Вопрос: {question}</i>",
    },
    "fixed": {
        "uz": "✏️ <b>Huquqshunos javobni tuzatdi.</b>\n\n<i>Savol: {question}</i>\n\n{answer}",
        "ru": "✏️ <b>Юрист исправил ответ.</b>\n\n<i>Вопрос: {question}</i>\n\n{answer}",
    },
}


def tr(key: str, lang: str, **kwargs: str) -> str:
    text = TEXTS[key]["ru" if lang == "ru" else "uz"]
    return text.format(**kwargs) if kwargs else text


def with_review_button(
    kb: InlineKeyboardMarkup | None, inquiry_id: int, lang: str
) -> InlineKeyboardMarkup | None:
    """Add the review button under an AI answer; off while the lawyer section is closed to clients."""
    if not is_visible("lawyer"):
        return kb
    row = [InlineKeyboardButton(text=tr("btn", lang), callback_data=f"rev:req:{inquiry_id}")]
    return InlineKeyboardMarkup(inline_keyboard=[*(kb.inline_keyboard if kb else []), row])


def _short(text: str | None, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def staff_card(inquiry: Inquiry, user: User) -> str:
    name = html.escape(user.full_name or "Noma'lum")
    question = inquiry.question_text or inquiry.stt_transcript
    return (
        f"🔎 <b>JAVOBNI TEKSHIRISH №{inquiry.id}</b>\n\n"
        f"<b>Mijoz:</b> <a href=\"tg://user?id={user.telegram_id}\">{name}</a>\n\n"
        f"<b>Savol:</b>\n{html.escape(_short(question, MAX_QUESTION_CHARS))}\n\n"
        f"<b>AI javobi:</b>\n{html.escape(_short(inquiry.final_response, MAX_ANSWER_CHARS))}"
    )


def staff_kb(inquiry_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ To'g'ri, tasdiqlayman", callback_data=f"rev:ok:{inquiry_id}"),
                InlineKeyboardButton(text="✏️ Tuzataman", callback_data=f"rev:fix:{inquiry_id}"),
            ]
        ]
    )


def _id(callback: CallbackQuery) -> int:
    return int((callback.data or "").rsplit(":", 1)[1])


def _client_question(inquiry: Inquiry) -> str:
    return html.escape(_short(inquiry.question_text or inquiry.stt_transcript, 200), quote=False)


async def _recipient_tiers(session: AsyncSession) -> list[tuple[str, list[int]]]:
    """Who gets the card, in order: notification groups, then lawyers, then admins.

    The next tier is tried only when nobody in the previous one could be reached, so a
    removed or stale group no longer drops the request.
    """
    groups = await AccessService.get_active_group_ids(session)
    lawyers = sorted(await AccessService.get_active_lawyer_ids(session))
    admins = sorted(await AccessService.get_active_admin_ids(session) - set(lawyers))
    return [("group", groups), ("lawyer", lawyers), ("admin", admins)]


async def _remember_migrated_group(session: AsyncSession, old_id: int, new_id: int) -> None:
    """A staff group became a supergroup: keep its access row under the new chat id."""
    stmt = select(SystemAccess).where(SystemAccess.telegram_id.in_((old_id, new_id)))
    rows = (await session.execute(stmt)).scalars().all()
    old = next((r for r in rows if r.telegram_id == old_id and r.role == "group"), None)
    if old is not None and not any(r.telegram_id == new_id for r in rows):
        old.telegram_id = new_id
        await session.commit()
        logger.info("Staff group %s moved to %s; access row updated", old_id, new_id)


async def _send(
    session: AsyncSession, bot: Bot, chat_id: int, text: str, kb: InlineKeyboardMarkup
) -> bool:
    try:
        await bot.send_message(chat_id, text, reply_markup=kb)
        return True
    except TelegramMigrateToChat as e:
        try:
            await bot.send_message(e.migrate_to_chat_id, text, reply_markup=kb)
        except TelegramAPIError as e2:
            logger.warning("Review card to migrated group %s failed: %s", e.migrate_to_chat_id, e2)
            return False
        await _remember_migrated_group(session, chat_id, e.migrate_to_chat_id)
        return True
    except TelegramAPIError as e:
        logger.warning("Review card to %s failed: %s", chat_id, e)
        return False


async def deliver_review_card(
    session: AsyncSession, bot: Bot, text: str, kb: InlineKeyboardMarkup
) -> int:
    """Send the card to the first tier where at least one chat accepts it; how many got it."""
    for role, chat_ids in await _recipient_tiers(session):
        delivered = 0
        for chat_id in chat_ids:
            delivered += await _send(session, bot, chat_id, text, kb)
        if delivered:
            return delivered
        if chat_ids:
            logger.warning("No %s chat accepted the review card (%s); trying the next", role, chat_ids)
    return 0


@router.callback_query(F.data.regexp(r"^rev:req:\d+$"))
async def handle_review_request(
    callback: CallbackQuery, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    lang = user.language if user else "uz"
    inquiry = await session.get(Inquiry, _id(callback))
    if not user or inquiry is None or inquiry.user_id != user.id:
        await callback.answer(tr("not_found", lang), show_alert=True)
        return
    if inquiry.status == InquiryStatus.REVIEWING.value:
        await callback.answer(tr("already_sent", lang), show_alert=True)
        return
    if inquiry.status == InquiryStatus.APPROVED.value:
        await callback.answer(tr("already_done", lang), show_alert=True)
        return
    if not await deliver_review_card(session, bot, staff_card(inquiry, user), staff_kb(inquiry.id)):
        logger.error("Review request #%d reached nobody (no reachable group/lawyer/admin)", inquiry.id)
        await callback.answer(tr("no_staff", lang), show_alert=True)
        return
    inquiry.status = InquiryStatus.REVIEWING.value
    await session.commit()
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(tr("sent", lang))


async def _staff_inquiry(callback: CallbackQuery, session: AsyncSession) -> Inquiry | None:
    """The inquiry still waiting for review, if the caller is staff; answers the callback otherwise."""
    if not await AccessService.is_staff(session, callback.from_user.id):
        await callback.answer("Faqat huquqshunoslar uchun", show_alert=True)
        return None
    inquiry = await session.get(Inquiry, _id(callback))
    if inquiry is None or inquiry.status != InquiryStatus.REVIEWING.value:
        await callback.answer("Bu javob allaqachon ko'rib chiqilgan", show_alert=True)
        return None
    return inquiry


async def _close_card(callback: CallbackQuery, label: str) -> None:
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
            await callback.message.reply(label)
        except TelegramAPIError as e:
            logger.debug("Could not update review card: %s", e)


async def _notify_client(bot: Bot, session: AsyncSession, inquiry: Inquiry, text_key: str, answer: str = "") -> None:
    client = await session.get(User, inquiry.user_id)
    if client is None:
        return
    text = tr(text_key, client.language, question=_client_question(inquiry), answer=html.escape(answer, quote=False))
    try:
        await bot.send_message(client.telegram_id, text)
    except TelegramAPIError as e:
        logger.warning("Review result to client %s failed: %s", client.telegram_id, e)


def _approve(inquiry: Inquiry, lawyer_id: int, final_response: str | None = None) -> None:
    if final_response is not None:
        inquiry.final_response = final_response
    inquiry.status = InquiryStatus.APPROVED.value
    inquiry.lawyer_id = lawyer_id
    inquiry.answered_at = datetime.now(UTC)


@router.callback_query(F.data.regexp(r"^rev:ok:\d+$"))
async def handle_review_ok(callback: CallbackQuery, session: AsyncSession, bot: Bot) -> None:
    inquiry = await _staff_inquiry(callback, session)
    if inquiry is None:
        return
    _approve(inquiry, callback.from_user.id)
    await session.commit()
    await callback.answer("Tasdiqlandi")
    await _close_card(callback, f"✅ Tasdiqlandi — {html.escape(callback.from_user.full_name)}")
    await _notify_client(bot, session, inquiry, "approved")


@router.callback_query(F.data.regexp(r"^rev:fix:\d+$"))
async def handle_review_fix(
    callback: CallbackQuery, session: AsyncSession, bot: Bot, state: FSMContext
) -> None:
    inquiry = await _staff_inquiry(callback, session)
    if inquiry is None:
        return
    lawyer_id = callback.from_user.id
    try:
        await bot.send_message(
            lawyer_id,
            f"✏️ №{inquiry.id} uchun to'g'ri javobni bitta xabarda yozing. "
            "U mijozga sizning tuzatishingiz sifatida yuboriladi.",
        )
    except TelegramAPIError:
        await callback.answer("Avval botga shaxsiy chatda /start yozing", show_alert=True)
        return
    # The card may be in a group: the correction is collected in the lawyer's private chat.
    private = FSMContext(storage=state.storage, key=StorageKey(bot_id=bot.id, chat_id=lawyer_id, user_id=lawyer_id))
    await private.set_state(AnswerReviewStates.waiting_fix)
    await private.set_data({"inquiry_id": inquiry.id})
    await callback.answer("Javobni shaxsiy chatda yozing")


@router.message(AnswerReviewStates.waiting_fix, F.chat.type == "private", F.text)
async def handle_review_fix_text(message: Message, state: FSMContext, session: AsyncSession, bot: Bot) -> None:
    if message.from_user is None or not await AccessService.is_staff(session, message.from_user.id):
        await state.clear()
        return
    text = (message.text or "").strip()
    if len(text) > MAX_FIX_CHARS:
        await message.answer(f"Javob juda uzun ({len(text)} belgi). {MAX_FIX_CHARS} belgigacha qisqartiring.")
        return
    inquiry_id = int((await state.get_data()).get("inquiry_id") or 0)
    await state.clear()
    inquiry = await session.get(Inquiry, inquiry_id)
    if inquiry is None or inquiry.status != InquiryStatus.REVIEWING.value:
        await message.answer("Bu javob allaqachon ko'rib chiqilgan.")
        return
    _approve(inquiry, message.from_user.id, final_response=text)
    await session.commit()
    await _notify_client(bot, session, inquiry, "fixed", answer=text)
    await message.answer(f"✅ №{inquiry.id}: tuzatilgan javob mijozga yuborildi.")

"""Push content handlers: /bildirishnomalar settings, quiz answers and opt-out buttons."""

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.push_keyboards import QUIZ_OPTIONS, push_kind_label, push_settings_kb
from app.db.models.push import PUSH_KINDS, DailyQuestion
from app.db.models.user import User
from app.services import push_service

logger = logging.getLogger(__name__)

router = Router(name="push_router")
router.message.filter(F.chat.type == "private")

SETTINGS_TEXT = {
    "uz": "🔔 <b>Bildirishnomalar</b>\n\nQaysi xabarlarni olishni tanlang (bosib yoqing/o'chiring):",
    "ru": "🔔 <b>Уведомления</b>\n\nВыберите, какие сообщения получать (нажмите, чтобы включить/выключить):",
}


def _lang(user: User | None) -> str:
    return "ru" if user is not None and user.language == "ru" else "uz"


@router.message(Command("bildirishnomalar", "notifications"))
async def handle_push_settings(message: Message, session: AsyncSession, user: User | None = None) -> None:
    """Show toggles for each push kind."""
    if user is None:
        return
    await push_service.mark_blocked(session, user.id, blocked=False)
    setting = await push_service.get_push_setting(session, user.id)
    await session.commit()
    lang = _lang(user)
    await message.answer(SETTINGS_TEXT[lang], reply_markup=push_settings_kb(push_service.setting_states(setting), lang))


@router.callback_query(F.data.startswith("push:toggle:"))
async def handle_push_toggle(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    kind = (callback.data or "").removeprefix("push:toggle:")
    if user is None or kind not in PUSH_KINDS:
        await callback.answer()
        return
    setting = await push_service.toggle_push(session, user.id, kind)
    lang = _lang(user)
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(
            reply_markup=push_settings_kb(push_service.setting_states(setting), lang)
        )
    state = "yoqildi" if getattr(setting, kind) else "o'chirildi"
    if lang == "ru":
        state = "включено" if getattr(setting, kind) else "отключено"
    await callback.answer(f"{push_kind_label(kind, lang)}: {state}")


@router.callback_query(F.data.startswith("push:off:"))
async def handle_push_off(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    """One-tap opt-out from the button under a push."""
    kind = (callback.data or "").removeprefix("push:off:")
    if user is None or kind not in PUSH_KINDS:
        await callback.answer()
        return
    await push_service.set_push_enabled(session, user.id, kind, enabled=False)
    lang = _lang(user)
    text = (
        f"🔕 {push_kind_label(kind, lang)} o'chirildi. Qayta yoqish: /bildirishnomalar"
        if lang == "uz"
        else f"🔕 {push_kind_label(kind, lang)} отключено. Включить снова: /bildirishnomalar"
    )
    await callback.answer(text, show_alert=True)


@router.callback_query(F.data.startswith("dq:"))
async def handle_quiz_answer(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    """Grade a daily-question answer and show the explanation with its source."""
    parts = (callback.data or "").split(":")
    if user is None or len(parts) != 3 or not parts[1].isdigit() or parts[2] not in QUIZ_OPTIONS:
        await callback.answer()
        return
    question = (
        await session.execute(select(DailyQuestion).where(DailyQuestion.id == int(parts[1])))
    ).scalar_one_or_none()
    if question is None:
        await callback.answer("Savol topilmadi" if _lang(user) == "uz" else "Вопрос не найден", show_alert=True)
        return
    result = await push_service.record_answer(session, user.id, question, parts[2])
    await callback.answer("✅" if result.is_correct else "❌")
    if isinstance(callback.message, Message):
        await callback.message.answer(
            push_service.format_answer_feedback(question, result), disable_web_page_preview=True
        )

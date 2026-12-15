"""Push content handlers: /bildirishnomalar settings, quiz answers, opt-out buttons and the
weekly law-news digest (opt-out, toggle and a preview command for the team)."""

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import menu_sections
from app.bot.keyboards.push_keyboards import QUIZ_OPTIONS, push_kind_label, push_settings_kb
from app.db.models.push import PUSH_KINDS, DailyQuestion
from app.db.models.user import User
from app.services import law_updates, push_service

logger = logging.getLogger(__name__)

router = Router(name="push_router")
router.message.filter(F.chat.type == "private")

SETTINGS_TEXT = {
    "uz": "🔔 <b>Bildirishnomalar</b>\n\nQaysi xabarlarni olishni tanlang (bosib yoqing/o'chiring):",
    "ru": "🔔 <b>Уведомления</b>\n\nВыберите, какие сообщения получать (нажмите, чтобы включить/выключить):",
}


LAW_LABEL = {"uz": "Qonun yangiliklari (haftalik)", "ru": "Новости законодательства (раз в неделю)"}


def _lang(user: User | None) -> str:
    return "ru" if user is not None and user.language == "ru" else "uz"


async def _settings_kb(session: AsyncSession, user: User, lang: str) -> InlineKeyboardMarkup:
    """Toggles for the daily pushes plus one row for the weekly law digest."""
    setting = await push_service.get_push_setting(session, user.id)
    kb = push_settings_kb(push_service.setting_states(setting), lang)
    law_on = not await law_updates.is_opted_out(session, user.id)
    row = [
        InlineKeyboardButton(
            text=f"{'✅' if law_on else '🔕'} {LAW_LABEL[lang]}", callback_data=law_updates.TOGGLE_CALLBACK
        )
    ]
    return InlineKeyboardMarkup(inline_keyboard=[*kb.inline_keyboard, row])


@router.message(Command("bildirishnomalar", "notifications"))
async def handle_push_settings(message: Message, session: AsyncSession, user: User | None = None) -> None:
    """Show toggles for each push kind."""
    if user is None:
        return
    await push_service.mark_blocked(session, user.id, blocked=False)
    lang = _lang(user)
    kb = await _settings_kb(session, user, lang)
    await session.commit()
    await message.answer(SETTINGS_TEXT[lang], reply_markup=kb)


@router.callback_query(F.data.startswith("push:toggle:"))
async def handle_push_toggle(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    kind = (callback.data or "").removeprefix("push:toggle:")
    if user is None or kind not in PUSH_KINDS:
        await callback.answer()
        return
    setting = await push_service.toggle_push(session, user.id, kind)
    lang = _lang(user)
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=await _settings_kb(session, user, lang))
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


# ---------------------------------------------------------------- weekly law digest

LAW_OFF_TEXT = {
    "uz": "🔕 Haftalik qonun yangiliklari o'chirildi. Qayta yoqish: /bildirishnomalar",
    "ru": "🔕 Новости законодательства отключены. Включить снова: /bildirishnomalar",
}
LAW_STATE_TEXT = {
    "uz": ("Qonun yangiliklari: yoqildi", "Qonun yangiliklari: o'chirildi"),
    "ru": ("Новости законодательства: включено", "Новости законодательства: отключено"),
}
PREVIEW_NOTE = {
    "uz": "👁 Namuna (faqat sizga ko'rinadi, hech kimga yuborilmadi). Oxirgi 7 kun: {n} ta hujjat.",
    "ru": "👁 Образец (виден только вам, никому не отправлен). За 7 дней: документов {n}.",
}
PREVIEW_FAILED = {
    "uz": "Lex.uz lentasini hozir o'qib bo'lmadi. Keyinroq urinib ko'ring.",
    "ru": "Сейчас не удалось прочитать ленту Lex.uz. Попробуйте позже.",
}


@router.callback_query(F.data == law_updates.OFF_CALLBACK)
async def handle_law_digest_off(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    """One-tap opt-out from the button under a digest."""
    if user is None:
        await callback.answer()
        return
    await law_updates.set_subscribed(session, user.id, subscribed=False)
    await callback.answer(LAW_OFF_TEXT[_lang(user)], show_alert=True)


@router.callback_query(F.data == law_updates.TOGGLE_CALLBACK)
async def handle_law_digest_toggle(
    callback: CallbackQuery, session: AsyncSession, user: User | None = None
) -> None:
    """The law-digest row in /bildirishnomalar."""
    if user is None:
        await callback.answer()
        return
    now_on = await law_updates.is_opted_out(session, user.id)
    await law_updates.set_subscribed(session, user.id, subscribed=now_on)
    lang = _lang(user)
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=await _settings_kb(session, user, lang))
    await callback.answer(LAW_STATE_TEXT[lang][0 if now_on else 1])


@router.message(Command("qonunyangiliklari"))
async def handle_law_digest_preview(message: Message, session: AsyncSession, user: User | None = None) -> None:
    """Team only: show the digest as it would look now, to this chat alone. Nothing is broadcast."""
    if user is None or message.from_user is None or not menu_sections.is_team_member(message.from_user.id):
        return
    lang = _lang(user)
    try:
        text, count = await law_updates.preview(session, lang)
    except law_updates.FeedError as exc:
        logger.warning("Law digest preview failed: %s", exc)
        await message.answer(PREVIEW_FAILED[lang])
        return
    await message.answer(PREVIEW_NOTE[lang].format(n=count))
    await message.answer(text, reply_markup=law_updates.digest_keyboard(lang), disable_web_page_preview=True)

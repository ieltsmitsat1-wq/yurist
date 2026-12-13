"""Fines section: analyze a fine notice (photo, PDF/DOCX or text) and offer a complaint."""

import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.public.drafting import (
    download_file,
    finish_drafting,
    get_drafting_service,
    legal_context,
    message_text,
    plan_and_ask,
)
from app.bot.handlers.public.inquiry import _check_preconditions, _send_safe_response
from app.bot.keyboards.keyboards import MENU_FINES
from app.bot.states import FineStates
from app.db.models.user import User
from app.db.models.user_document import DIRECTION_SENT
from app.services.ai.document import DocumentParser
from app.services.chat_service import ChatService
from app.services.user_document_service import UserDocumentService
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

router = Router(name="fines_router")
router.message.filter(F.chat.type == "private")

MAX_FINE_TEXT = 6000
_IMAGE_EXTS = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}

TEXTS: dict[str, dict[str, str]] = {
    "ask": {
        "uz": (
            "🚦 <b>Jarimalar</b>\n\n"
            "Jarima qarorining rasmini, PDF faylini yuboring yoki holatni yozing.\n"
            "Huquqshunos yordamchisi: nima uchun jarima, uni bekor qilish imkoniyati va keyingi qadamni aytadi."
        ),
        "ru": (
            "🚦 <b>Штрафы</b>\n\n"
            "Отправьте фото постановления, PDF или опишите ситуацию.\n"
            "Помощник юриста подскажет: за что штраф, можно ли его отменить и что делать дальше."
        ),
    },
    "reading": {"uz": "🔎 Hujjat o'qilmoqda...", "ru": "🔎 Читаю документ..."},
    "unreadable": {
        "uz": "Hujjatdan matnni o'qib bo'lmadi. Aniqroq rasm yuboring yoki holatni yozing.",
        "ru": "Не удалось прочитать документ. Пришлите более чёткое фото или опишите ситуацию.",
    },
    "bad_format": {
        "uz": "Rasm, PDF, Word fayl yoki matn yuboring.",
        "ru": "Отправьте фото, PDF, Word или текст.",
    },
    "complaint": {"uz": "📝 Shikoyat arizasini tayyorlash", "ru": "📝 Составить жалобу"},
    "consult": {"uz": "📞 Huquqshunos bilan bog'lanish", "ru": "📞 Связаться с юристом"},
    "expired": {
        "uz": "Jarima ma'lumotlari topilmadi. «🚦 Jarimalar» bo'limini qaytadan oching.",
        "ru": "Данные о штрафе не найдены. Откройте раздел «🚦 Штрафы» заново.",
    },
    "error": {
        "uz": "Tahlil qilishda xatolik yuz berdi. Birozdan so'ng qayta urinib ko'ring.",
        "ru": "Не удалось выполнить анализ. Попробуйте чуть позже.",
    },
}


def tr(key: str, lang: str) -> str:
    return TEXTS[key]["ru" if lang == "ru" else "uz"]


def _result_kb(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=tr("complaint", lang), callback_data="fine:complaint")],
            [
                InlineKeyboardButton(
                    text=tr("consult", lang), callback_data="lreq:start"
                )
            ],
        ]
    )


@router.message(Command("jarima"))
@router.message(F.text.in_(set(MENU_FINES.values())))
async def handle_fines_entry(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    lang = user.language if user else "uz"
    if not await _check_preconditions(message, user, session=session):
        return
    await state.set_state(FineStates.waiting_input)
    await message.answer(tr("ask", lang))


async def _read_fine(message: Message, bot: Bot, user: User, session: AsyncSession) -> str | None:
    """Extract the fine's text from the message; stores uploaded files. None = unsupported."""
    lang = user.language
    drafting = get_drafting_service()
    if message.photo:
        photo = message.photo[-1]
        await message.answer(tr("reading", lang))
        text = await drafting.read_fine_image(
            await download_file(bot, photo.file_id), "image/jpeg", lang
        )
        await _store_upload(session, user, "Jarima (rasm)", "jarima.jpg", photo.file_id)
        return text
    if message.document:
        name = message.document.file_name or "jarima.pdf"
        ext = name.lower().rsplit(".", 1)[-1]
        if ext not in ("pdf", "docx", "txt", *_IMAGE_EXTS):
            return None
        await message.answer(tr("reading", lang))
        data = await download_file(bot, message.document.file_id)
        if ext in _IMAGE_EXTS:
            text = await drafting.read_fine_image(data, _IMAGE_EXTS[ext], lang)
        else:
            text = DocumentParser.extract_text(name, data)
        await _store_upload(session, user, f"Jarima: {name}", name, message.document.file_id)
        return text
    return await message_text(message, bot, lang)


async def _store_upload(
    session: AsyncSession, user: User, title: str, file_name: str, file_id: str
) -> None:
    await UserDocumentService.save(
        session,
        user_id=user.id,
        direction=DIRECTION_SENT,
        kind="fine",
        title=title,
        file_name=file_name,
        telegram_file_id=file_id,
    )


@router.message(FineStates.waiting_input)
async def handle_fine_input(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
    user: User | None = None,
) -> None:
    if not user:
        return
    lang = user.language
    try:
        fine_text = await _read_fine(message, bot, user, session)
        if fine_text is None:
            await message.answer(tr("bad_format", lang))
            return
        fine_text = fine_text.strip()[:MAX_FINE_TEXT]
        if not fine_text:
            await message.answer(tr("unreadable", lang))
            return
        await bot.send_chat_action(chat_id=message.chat.id, action="typing")
        context = await legal_context(f"ma'muriy jarima shikoyat {fine_text[:500]}", session)
        analysis = await get_drafting_service().analyze_fine(fine_text, lang, context)
    except Exception as e:  # noqa: BLE001
        logger.error("Fine analysis failed: %s", e)
        await message.answer(tr("error", lang))
        return

    # Leave the section but keep the fine text for the complaint button.
    await state.set_state(None)
    await state.update_data(fine_text=fine_text)
    await _send_safe_response(message, f"🚦 {analysis}", _result_kb(lang))
    await UserService.decrement_question(session, user)
    await ChatService.log_message(
        session=session,
        user_id=user.id,
        telegram_id=user.telegram_id,
        sender_type="bot",
        text=analysis,
    )


@router.callback_query(F.data == "fine:complaint")
async def handle_fine_complaint(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
    user: User | None = None,
) -> None:
    await callback.answer()
    if not user or not isinstance(callback.message, Message):
        return
    lang = user.language
    fine_text = str((await state.get_data()).get("fine_text") or "")
    if not fine_text:
        await callback.message.answer(tr("expired", lang))
        return
    if not await _check_preconditions(callback.message, user, session=session):
        return
    prefix = (
        "Ushbu jarima qaroriga shikoyat arizasi kerak. Jarima ma'lumotlari:\n"
        if lang == "uz"
        else "Нужна жалоба на это постановление о штрафе. Данные штрафа:\n"
    )
    try:
        plan = await plan_and_ask(callback.message, state, bot, user, prefix + fine_text, session)
    except Exception as e:  # noqa: BLE001
        logger.error("Complaint planning failed: %s", e)
        await state.clear()
        await callback.message.answer(tr("error", lang))
        return
    if not plan.questions:
        await finish_drafting(callback.message, state, session, bot, user, answers="")

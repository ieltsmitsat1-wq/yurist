"""'My documents' section: files the user sent and documents the bot prepared."""

import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.keyboards import MENU_MY_DOCS
from app.db.models.user import User
from app.db.models.user_document import DIRECTION_RECEIVED, DIRECTION_SENT
from app.services.user_document_service import UserDocumentService

logger = logging.getLogger(__name__)

router = Router(name="my_documents_router")
router.message.filter(F.chat.type == "private")

LIST_LIMIT = 10

TEXTS: dict[str, dict[str, str]] = {
    "summary": {
        "uz": "🗂 <b>Mening hujjatlarim</b>\n\n📤 Yuborilgan: <b>{sent}</b>\n📥 Qabul qilingan: <b>{received}</b>",
        "ru": "🗂 <b>Мои документы</b>\n\n📤 Отправленные: <b>{sent}</b>\n📥 Полученные: <b>{received}</b>",
    },
    "sent": {"uz": "📤 Yuborilganlar", "ru": "📤 Отправленные"},
    "received": {"uz": "📥 Qabul qilinganlar", "ru": "📥 Полученные"},
    "empty": {"uz": "Bu bo'limda hujjat yo'q.", "ru": "В этом разделе документов нет."},
    "pick": {"uz": "Hujjatni tanlang (oxirgi {n} ta):", "ru": "Выберите документ (последние {n}):"},
    "missing": {"uz": "Hujjat topilmadi.", "ru": "Документ не найден."},
    "failed": {
        "uz": "Faylni qayta yuborib bo'lmadi.",
        "ru": "Не удалось отправить файл повторно.",
    },
}


def tr(key: str, lang: str, **kwargs: object) -> str:
    text = TEXTS[key]["ru" if lang == "ru" else "uz"]
    return text.format(**kwargs) if kwargs else text


def _summary_kb(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=tr("sent", lang), callback_data=f"mydocs:{DIRECTION_SENT}"),
                InlineKeyboardButton(
                    text=tr("received", lang), callback_data=f"mydocs:{DIRECTION_RECEIVED}"
                ),
            ]
        ]
    )


@router.message(Command("hujjatlarim"))
@router.message(F.text.in_(set(MENU_MY_DOCS.values())))
async def handle_my_documents(
    message: Message, session: AsyncSession, user: User | None = None
) -> None:
    if not user:
        return
    lang = user.language
    counts = await UserDocumentService.count_by_direction(session, user.id)
    await message.answer(
        tr(
            "summary",
            lang,
            sent=counts.get(DIRECTION_SENT, 0),
            received=counts.get(DIRECTION_RECEIVED, 0),
        ),
        reply_markup=_summary_kb(lang),
    )


@router.callback_query(F.data.in_({f"mydocs:{DIRECTION_SENT}", f"mydocs:{DIRECTION_RECEIVED}"}))
async def handle_my_documents_list(
    callback: CallbackQuery, session: AsyncSession, user: User | None = None
) -> None:
    await callback.answer()
    if not user or not callback.data or not isinstance(callback.message, Message):
        return
    lang = user.language
    direction = callback.data.split(":", 1)[1]
    docs = await UserDocumentService.list_by_direction(session, user.id, direction, LIST_LIMIT)
    if not docs:
        await callback.message.answer(tr("empty", lang))
        return
    rows = [
        [
            InlineKeyboardButton(
                text=f"📄 {doc.title[:40]} · {doc.created_at:%d.%m.%Y}",
                callback_data=f"mydoc:{doc.id}",
            )
        ]
        for doc in docs
    ]
    await callback.message.answer(
        tr("pick", lang, n=LIST_LIMIT), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.callback_query(F.data.startswith("mydoc:"))
async def handle_my_document_resend(
    callback: CallbackQuery, session: AsyncSession, user: User | None = None
) -> None:
    await callback.answer()
    if not user or not callback.data or not isinstance(callback.message, Message):
        return
    lang = user.language
    raw_id = callback.data.split(":", 1)[1]
    doc = (
        await UserDocumentService.get_for_user(session, user.id, int(raw_id))
        if raw_id.isdigit()
        else None
    )
    if not doc:
        await callback.message.answer(tr("missing", lang))
        return
    try:
        if doc.file_name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) and doc.kind == "fine":
            await callback.message.answer_photo(doc.telegram_file_id, caption=doc.title)
        else:
            await callback.message.answer_document(doc.telegram_file_id, caption=doc.title)
    except Exception as e:  # noqa: BLE001
        logger.warning("Resending document %s failed: %s", doc.id, e)
        await callback.message.answer(tr("failed", lang))

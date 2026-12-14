"""«📚 Kodekslar» section: list of codes → code card with its Lex.uz page and DOCX/PDF files.

Callback data: ``kdx:home``, ``kdx:c:<code>``, ``kdx:f:<code>:<lat|cyr|ru>`` (DOCX) and
``kdx:p:<code>:<lat|cyr|ru>`` (PDF); code = index in ``legal_codes.CODES``.
"""

import html
import logging
from contextlib import suppress

import httpx
from aiogram import F, Router
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.menu_sections import MENU_CODES
from app.db.models.legal_code_upload import LegalCodeUpload
from app.db.models.user import User
from app.services import legal_codes as lc

logger = logging.getLogger(__name__)

router = Router(name="codes_router")
router.message.filter(F.chat.type == "private")

TEXTS: dict[str, dict[str, str]] = {
    "home": {
        "uz": (
            "📚 <b>Kodekslar</b>\n\n"
            "Kerakli kodeksni tanlang. Matn Lex.uz (qonunchilik ma'lumotlari milliy bazasi)dagi "
            "amaldagi tahririda beriladi."
        ),
        "ru": (
            "📚 <b>Кодексы</b>\n\n"
            "Выберите кодекс. Текст берётся в действующей редакции с Lex.uz "
            "(национальная база данных законодательства)."
        ),
    },
    "card": {
        "uz": (
            "📕 <b>{title}</b>\n\n"
            "Lex.uz'da o'qing yoki DOCX yoki PDF faylini oling. Fayl so'raganingizda matn "
            "Lex.uz'dan olinadi, shuning uchun u amaldagi tahrirda bo'ladi."
        ),
        "ru": (
            "📕 <b>{title}</b>\n\n"
            "Читайте на Lex.uz или получите файл DOCX или PDF. Файл собирается из текста на "
            "Lex.uz, поэтому он в действующей редакции."
        ),
    },
    "read": {"uz": "🌐 Lex.uz'da o'qish", "ru": "🌐 Читать на Lex.uz"},
    "file_lat": {"uz": "o'zbekcha (lotin)", "ru": "узбекский (латиница)"},
    "file_cyr": {"uz": "ўзбекча (кирилл)", "ru": "узбекский (кириллица)"},
    "file_ru": {"uz": "ruscha", "ru": "русский"},
    "back": {"uz": "🔙 Orqaga", "ru": "🔙 Назад"},
    "stale": {
        "uz": "Ro'yxat yangilandi, qaytadan tanlang.",
        "ru": "Список обновился, выберите заново.",
    },
    "preparing": {
        "uz": "⏳ Kodeks matni Lex.uz'dan olinmoqda. Bu bir daqiqagacha vaqt olishi mumkin.",
        "ru": "⏳ Получаю текст кодекса с Lex.uz. Это может занять до минуты.",
    },
    "busy": {"uz": "Fayl tayyorlanmoqda…", "ru": "Файл готовится…"},
    "caption": {
        "uz": "📕 {title}\nLex.uz, {date} holatiga.",
        "ru": "📕 {title}\nLex.uz, по состоянию на {date}.",
    },
    "caption_own": {"uz": "📕 {title}", "ru": "📕 {title}"},
    "failed": {
        "uz": (
            "Lex.uz hozir javob bermadi, fayl tayyorlab bo'lmadi. Kodeksni Lex.uz'da o'qishingiz "
            "yoki birozdan keyin qayta urinib ko'rishingiz mumkin."
        ),
        "ru": (
            "Lex.uz сейчас не ответил, файл собрать не удалось. Кодекс можно прочитать на Lex.uz "
            "или попробовать чуть позже."
        ),
    },
    "older": {
        "uz": "Lex.uz hozir javob bermadi, shuning uchun oldingi fayl yuborildi ({date} holatiga).",
        "ru": "Lex.uz сейчас не ответил, поэтому отправлен прежний файл (на {date}).",
    },
}

_FILE_BUTTON = {lc.LAT: "file_lat", lc.CYR: "file_cyr", lc.RU: "file_ru"}
# Callback prefix and button mark of each file format.
_FORMAT_PREFIX = {lc.DOCX: "f", lc.PDF: "p"}
_PREFIX_FORMAT = {prefix: fmt for fmt, prefix in _FORMAT_PREFIX.items()}
_FORMAT_ICON = {lc.DOCX: "📄 DOCX", lc.PDF: "📕 PDF"}


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _link_variant(lang: str) -> str:
    return lc.RU if lang == "ru" else lc.LAT


def home_view(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    rows = [[_btn(code.title(lang), f"kdx:c:{i}")] for i, code in enumerate(lc.CODES)]
    return TEXTS["home"][lang], InlineKeyboardMarkup(inline_keyboard=rows)


def code_view(index: int, lang: str) -> tuple[str, InlineKeyboardMarkup] | None:
    if not 0 <= index < len(lc.CODES):
        return None
    code = lc.CODES[index]
    rows = [
        [InlineKeyboardButton(text=TEXTS["read"][lang], url=code.page_url(_link_variant(lang)))]
    ]
    rows += [
        [
            _btn(
                f"{_FORMAT_ICON[fmt]} · {TEXTS[_FILE_BUTTON[v]][lang]}",
                f"kdx:{_FORMAT_PREFIX[fmt]}:{index}:{v}",
            )
            for fmt in lc.FORMATS
        ]
        for v in lc.VARIANTS
    ]
    rows.append([_btn(TEXTS["back"][lang], "kdx:home")])
    text = TEXTS["card"][lang].format(title=html.escape(code.title(lang)))
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def _caption(code: lc.LegalCode, variant: str, lang: str, built_at_text: str) -> str:
    return TEXTS["caption"][lang].format(title=code.file_title(variant), date=built_at_text)


def _read_kb(code: lc.LegalCode, lang: str) -> InlineKeyboardMarkup:
    url = code.page_url(_link_variant(lang))
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=TEXTS["read"][lang], url=url)]]
    )


async def send_uploaded_pdf(
    message: Message,
    session: AsyncSession,
    code: lc.LegalCode,
    row: LegalCodeUpload,
    variant: str,
    lang: str,
) -> None:
    """Send the team's own PDF: by its Telegram file_id once it has been sent before."""
    caption = TEXTS["caption_own"][lang].format(title=code.file_title(variant))
    if row.tg_file_id:
        with suppress(TelegramBadRequest):  # a file_id Telegram no longer knows: send the bytes
            await message.answer_document(row.tg_file_id, caption=caption)
            return
    with suppress(TelegramBadRequest):
        await message.bot.send_chat_action(message.chat.id, ChatAction.UPLOAD_DOCUMENT)  # type: ignore[union-attr]
    data = await lc.CodeUploads.data(session, row)
    sent = await message.answer_document(
        BufferedInputFile(data, filename=row.file_name), caption=caption
    )
    if sent.document is not None:
        await lc.CodeUploads.remember_file_id(session, row, sent.document.file_id)


async def send_code_file(
    message: Message,
    session: AsyncSession,
    index: int,
    variant: str,
    lang: str,
    fmt: str = lc.DOCX,
) -> None:
    """Send the code's file: the team's own PDF if there is one, else the cached copy while
    fresh, otherwise a new one from Lex.uz."""
    code = lc.CODES[index]
    if fmt == lc.PDF:
        own = await lc.CodeUploads.get(session, code.key, variant)
        if own is not None:
            await send_uploaded_pdf(message, session, code, own, variant, lang)
            return
    key = lc.cache_variant(variant, fmt)
    cached = await lc.CodeFileCache.get(session, code.key, key)
    if cached is not None and lc.CodeFileCache.is_fresh(cached):
        with suppress(TelegramBadRequest):  # a file_id Telegram no longer knows is rebuilt below
            await message.answer_document(
                cached.file_id,
                caption=_caption(code, variant, lang, lc.local_date(cached.built_at)),
            )
            return

    async with lc.build_lock(code.key, key):
        # Someone else may have built it while this request waited for the lock.
        cached = await lc.CodeFileCache.get(session, code.key, key)
        if cached is not None and lc.CodeFileCache.is_fresh(cached):
            with suppress(TelegramBadRequest):
                await message.answer_document(
                    cached.file_id,
                    caption=_caption(code, variant, lang, lc.local_date(cached.built_at)),
                )
                return

        status = await message.answer(TEXTS["preparing"][lang])
        with suppress(TelegramBadRequest):
            await message.bot.send_chat_action(message.chat.id, ChatAction.UPLOAD_DOCUMENT)  # type: ignore[union-attr]
        try:
            built = await lc.build_code_file(code, variant, fmt=fmt)
        except (httpx.HTTPError, lc.CodeTextError) as exc:
            logger.warning("Code file %s/%s not built: %s", code.key, key, exc)
            with suppress(TelegramBadRequest):
                await status.delete()
            if cached is not None:
                with suppress(TelegramBadRequest):
                    date = lc.local_date(cached.built_at)
                    await message.answer_document(
                        cached.file_id,
                        caption=_caption(code, variant, lang, date)
                        + "\n\n"
                        + TEXTS["older"][lang].format(date=date),
                    )
                    return
            await message.answer(TEXTS["failed"][lang], reply_markup=_read_kb(code, lang))
            return

        sent = await message.answer_document(
            BufferedInputFile(built.data, filename=built.file_name),
            caption=_caption(code, variant, lang, lc.local_date(built.built_at)),
        )
        with suppress(TelegramBadRequest):
            await status.delete()
        if sent.document is not None:
            await lc.CodeFileCache.save(session, code.key, key, sent.document.file_id, built)


@router.message(F.text.in_(set(MENU_CODES.values())))
@router.message(Command("kodeks", "kodekslar"))
async def handle_codes_menu(message: Message, user: User | None = None) -> None:
    text, kb = home_view(_lang(user))
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("kdx:"))
async def cb_codes(
    callback: CallbackQuery, session: AsyncSession, user: User | None = None
) -> None:
    message = callback.message
    lang = _lang(user)
    if not isinstance(message, Message):
        await callback.answer()
        return
    parts = (callback.data or "").split(":")
    if parts[1:2] == ["home"]:
        await callback.answer()
        text, kb = home_view(lang)
        with suppress(TelegramBadRequest):  # "message is not modified" on a double tap
            await message.edit_text(text, reply_markup=kb)
        return

    index = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else -1
    if parts[1:2] == ["c"] and len(parts) == 3 and (view := code_view(index, lang)) is not None:
        await callback.answer()
        with suppress(TelegramBadRequest):
            await message.edit_text(view[0], reply_markup=view[1], disable_web_page_preview=True)
        return
    fmt = _PREFIX_FORMAT.get(parts[1]) if len(parts) > 1 else None
    if (
        fmt is not None
        and len(parts) == 4
        and 0 <= index < len(lc.CODES)
        and parts[3] in lc.VARIANTS
    ):
        await callback.answer(TEXTS["busy"][lang])
        await send_code_file(message, session, index, parts[3], lang, fmt)
        return

    await callback.answer(TEXTS["stale"][lang], show_alert=True)
    text, kb = home_view(lang)
    with suppress(TelegramBadRequest):
        await message.edit_text(text, reply_markup=kb)

"""Terms-of-use consent screen, /rozilik (status and withdrawal) and their buttons."""

import html
import io
import logging
import re
from functools import lru_cache

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaDocument,
    Message,
)
from aiogram.types import User as TelegramUser
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import consent_texts as ct
from app.bot.keyboards.keyboards import language_selection_kb, main_menu_kb, remove_kb
from app.db.models.user import User
from app.services.ai.assistant_intro import AI_NOTICE
from app.services.consent_service import TERMS_VERSION, ConsentService, format_accepted_at

logger = logging.getLogger(__name__)

router = Router(name="consent_router")
router.message.filter(F.chat.type == "private")

CALLBACK_PREFIX = "consent:"
_TAG = re.compile(r"<[^>]+>")

START_GREETING = "Assalomu alaykum! Muloqot tilini tanlang:\n\nЗдравствуйте! Выберите язык общения:"


def consent_lang(user: User | None, tg_user: TelegramUser | None = None) -> str:
    """Language for the consent screen: the one they chose, else their Telegram app's."""
    if user is not None and user.phone_number:
        return "ru" if user.language == "ru" else "uz"
    code = (tg_user.language_code or "") if tg_user else ""
    if code.startswith("ru"):
        return "ru"
    return "ru" if user is not None and user.language == "ru" else "uz"


def _other(lang: str) -> str:
    return "uz" if lang == "ru" else "ru"


def prompt_kb(lang: str) -> InlineKeyboardMarkup:
    b = ct.BUTTONS[lang]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=b["accept"], callback_data=f"consent:accept:{TERMS_VERSION}")],
            [
                InlineKeyboardButton(text=b["decline"], callback_data="consent:decline"),
                InlineKeyboardButton(text=b["other_lang"], callback_data=f"consent:lang:{_other(lang)}"),
            ],
        ]
    )


def _answer_kb(lang: str) -> InlineKeyboardMarkup:
    b = ct.BUTTONS[lang]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=b["accept"], callback_data=f"consent:accept:{TERMS_VERSION}")],
            [InlineKeyboardButton(text=b["decline"], callback_data="consent:decline")],
        ]
    )


def _status_kb(lang: str) -> InlineKeyboardMarkup:
    b = ct.BUTTONS[lang]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=b["full"], callback_data=f"consent:read:{lang}")],
            [InlineKeyboardButton(text=b["withdraw"], callback_data="consent:withdraw")],
        ]
    )


def _withdraw_kb(lang: str) -> InlineKeyboardMarkup:
    b = ct.BUTTONS[lang]
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=b["withdraw_yes"], callback_data="consent:withdraw_yes")],
            [InlineKeyboardButton(text=b["withdraw_no"], callback_data="consent:withdraw_no")],
        ]
    )


def _plain(text: str) -> str:
    return html.unescape(_TAG.sub("", text)).strip()


@lru_cache(maxsize=len(ct.LANGS))
def terms_docx(lang: str) -> bytes:
    """The full terms as a DOCX: section headings in bold, version line at the end."""
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"  # type: ignore[attr-defined]
    style.font.size = Pt(12)  # type: ignore[attr-defined]

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run(ct.DOC_TITLE[lang])
    run.bold = True
    run.font.size = Pt(14)

    blocks = ct.FULL_TERMS[lang].split("\n\n")[1:]  # the first block is the chat title
    for block in blocks:
        for line in block.splitlines():
            text = _plain(line)
            if not text:
                continue
            paragraph = doc.add_paragraph()
            is_heading = line.startswith("<b>") and line.rstrip().endswith("</b>")
            paragraph.add_run(text).bold = is_heading

    ending = doc.add_paragraph()
    ending.add_run(ct.DOC_VERSION_LINE[lang].format(version=TERMS_VERSION)).italic = True

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def terms_file(lang: str) -> BufferedInputFile:
    return BufferedInputFile(terms_docx(lang), filename=ct.DOC_FILENAME[lang])


async def send_consent_prompt(message: Message, lang: str) -> None:
    """The terms file with a short caption and the accept / decline / language buttons."""
    await message.answer_document(terms_file(lang), caption=ct.PROMPT[lang], reply_markup=prompt_kb(lang))


async def _continue_onboarding(message: Message, user: User) -> None:
    """After acceptance: the usual /start path (language and phone, or the main menu)."""
    if user.phone_number:
        lang = "ru" if user.language == "ru" else "uz"
        name = html.escape(user.full_name or ("уважаемый клиент" if lang == "ru" else "hurmatli mijoz"), quote=False)
        welcome = (
            f"Здравствуйте, <b>{name}</b>!\n{AI_NOTICE['ru']}\n\nНапишите вопрос или выберите нужный раздел:"
            if lang == "ru"
            else f"Assalomu alaykum, <b>{name}</b>!\n{AI_NOTICE['uz']}\n\nSavolingizni yozing yoki menyudan kerakli bo'limni tanlang:"
        )
        await message.answer(welcome, reply_markup=main_menu_kb(lang))
    else:
        await message.answer(START_GREETING, reply_markup=language_selection_kb())


def _callback_lang(callback: CallbackQuery, user: User | None) -> str:
    return consent_lang(user, callback.from_user)


@router.callback_query(F.data.startswith("consent:accept:"))
async def handle_accept(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None or not isinstance(callback.message, Message):
        await callback.answer()
        return
    lang = _callback_lang(callback, user)
    version = (callback.data or "").removeprefix("consent:accept:")
    if version != TERMS_VERSION:
        await callback.answer(ct.MESSAGES[lang]["stale_alert"], show_alert=True)
        await send_consent_prompt(callback.message, lang)
        return
    if not await ConsentService.has_accepted(session, user):
        await ConsentService.accept(session, user, lang)
        logger.info("User %d accepted terms version %s", user.id, TERMS_VERSION)
    await callback.answer()
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except TelegramAPIError as e:
        logger.debug("Could not clear consent buttons: %s", e)
    await callback.message.answer(ct.MESSAGES[lang]["accepted"])
    await _continue_onboarding(callback.message, user)


@router.callback_query(F.data == "consent:decline")
async def handle_decline(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    lang = _callback_lang(callback, user)
    await callback.answer()
    if user is not None and not await ConsentService.has_accepted(session, user):
        await ConsentService.decline(session, user, lang)
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except TelegramAPIError as e:
            logger.debug("Could not clear consent buttons: %s", e)
        await callback.message.answer(ct.MESSAGES[lang]["declined"], reply_markup=remove_kb())


@router.callback_query(F.data.startswith("consent:full:"))
async def handle_full_terms(callback: CallbackQuery) -> None:
    """Buttons on terms screens sent before the file version: answer with the file."""
    lang = (callback.data or "").removeprefix("consent:full:")
    lang = lang if lang in ct.LANGS else "uz"
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer_document(terms_file(lang), reply_markup=_answer_kb(lang))


@router.callback_query(F.data.startswith("consent:read:"))
async def handle_read_terms(callback: CallbackQuery) -> None:
    """Terms file from /rozilik, for someone who already accepted: no accept buttons."""
    lang = (callback.data or "").removeprefix("consent:read:")
    lang = lang if lang in ct.LANGS else "uz"
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer_document(terms_file(lang))


@router.callback_query(F.data.startswith("consent:lang:"))
async def handle_switch_language(callback: CallbackQuery) -> None:
    lang = (callback.data or "").removeprefix("consent:lang:")
    lang = lang if lang in ct.LANGS else "uz"
    await callback.answer()
    if not isinstance(callback.message, Message):
        return
    try:
        await callback.message.edit_media(
            InputMediaDocument(media=terms_file(lang), caption=ct.PROMPT[lang]),
            reply_markup=prompt_kb(lang),
        )
    except TelegramAPIError as e:
        logger.debug("Could not switch consent language in place, sending anew: %s", e)
        await send_consent_prompt(callback.message, lang)


@router.message(Command("rozilik"))
async def handle_consent_status(message: Message, session: AsyncSession, user: User | None = None) -> None:
    """Accepted users only (the consent middleware shows the terms to everyone else)."""
    if user is None:
        return
    lang = consent_lang(user, message.from_user)
    row = await ConsentService.latest(session, user.id)
    date = format_accepted_at(row.created_at) if row else "-"
    text = ct.MESSAGES[lang]["status"].format(version=TERMS_VERSION, date=date)
    await message.answer(text, reply_markup=_status_kb(lang))


@router.callback_query(F.data == "consent:withdraw")
async def handle_withdraw_ask(callback: CallbackQuery, user: User | None = None) -> None:
    lang = _callback_lang(callback, user)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(ct.MESSAGES[lang]["withdraw_confirm"], reply_markup=_withdraw_kb(lang))


@router.callback_query(F.data == "consent:withdraw_yes")
async def handle_withdraw(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    lang = _callback_lang(callback, user)
    await callback.answer()
    if user is None or not isinstance(callback.message, Message):
        return
    if await ConsentService.has_accepted(session, user):
        await ConsentService.withdraw(session, user, lang)
        logger.info("User %d withdrew consent to terms version %s", user.id, TERMS_VERSION)
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except TelegramAPIError as e:
        logger.debug("Could not clear withdraw buttons: %s", e)
    await callback.message.answer(ct.MESSAGES[lang]["withdrawn"], reply_markup=remove_kb())


@router.callback_query(F.data == "consent:withdraw_no")
async def handle_withdraw_cancel(callback: CallbackQuery, user: User | None = None) -> None:
    lang = _callback_lang(callback, user)
    await callback.answer()
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(ct.MESSAGES[lang]["withdraw_cancelled"])
        except TelegramAPIError as e:
            logger.debug("Could not edit withdraw message: %s", e)

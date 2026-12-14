"""Terms-of-use consent screen, /rozilik (status and withdrawal) and their buttons."""

import html
import logging

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from aiogram.types import User as TelegramUser
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import consent_texts as ct
from app.bot.keyboards.keyboards import language_selection_kb, main_menu_kb, remove_kb
from app.db.models.user import User
from app.services.consent_service import TERMS_VERSION, ConsentService, format_accepted_at

logger = logging.getLogger(__name__)

router = Router(name="consent_router")
router.message.filter(F.chat.type == "private")

CALLBACK_PREFIX = "consent:"
_TELEGRAM_LIMIT = 4000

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
            [InlineKeyboardButton(text=b["full"], callback_data=f"consent:full:{lang}")],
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


def split_for_telegram(text: str, limit: int = _TELEGRAM_LIMIT) -> list[str]:
    """Cut a long HTML text into messages at paragraph breaks, so no tag is split."""
    parts: list[str] = []
    current = ""
    for paragraph in text.split("\n\n"):
        candidate = f"{current}\n\n{paragraph}" if current else paragraph
        if len(candidate) > limit and current:
            parts.append(current)
            current = paragraph
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


async def send_consent_prompt(message: Message, lang: str) -> None:
    """Show the short terms notice with the accept / read / decline buttons."""
    await message.answer(ct.PROMPT[lang], reply_markup=prompt_kb(lang), disable_web_page_preview=True)


async def _send_full_terms(message: Message, lang: str, reply_markup: InlineKeyboardMarkup | None) -> None:
    chunks = split_for_telegram(ct.FULL_TERMS[lang])
    for i, chunk in enumerate(chunks):
        last = i == len(chunks) - 1
        await message.answer(chunk, reply_markup=reply_markup if last else None, disable_web_page_preview=True)


async def _continue_onboarding(message: Message, user: User) -> None:
    """After acceptance: the usual /start path (language and phone, or the main menu)."""
    if user.phone_number:
        lang = "ru" if user.language == "ru" else "uz"
        name = html.escape(user.full_name or ("уважаемый клиент" if lang == "ru" else "hurmatli mijoz"), quote=False)
        welcome = (
            f"Здравствуйте, <b>{name}</b>!\nНапишите вопрос или выберите нужный раздел:"
            if lang == "ru"
            else f"Assalomu alaykum, <b>{name}</b>!\nSavolingizni yozing yoki menyudan kerakli bo'limni tanlang:"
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
    lang = (callback.data or "").removeprefix("consent:full:")
    lang = lang if lang in ct.LANGS else "uz"
    await callback.answer()
    if isinstance(callback.message, Message):
        await _send_full_terms(callback.message, lang, _answer_kb(lang))


@router.callback_query(F.data.startswith("consent:read:"))
async def handle_read_terms(callback: CallbackQuery) -> None:
    """Full text from /rozilik, for someone who already accepted: no accept buttons."""
    lang = (callback.data or "").removeprefix("consent:read:")
    lang = lang if lang in ct.LANGS else "uz"
    await callback.answer()
    if isinstance(callback.message, Message):
        await _send_full_terms(callback.message, lang, None)


@router.callback_query(F.data.startswith("consent:lang:"))
async def handle_switch_language(callback: CallbackQuery) -> None:
    lang = (callback.data or "").removeprefix("consent:lang:")
    lang = lang if lang in ct.LANGS else "uz"
    await callback.answer()
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(
                ct.PROMPT[lang], reply_markup=prompt_kb(lang), disable_web_page_preview=True
            )
        except TelegramAPIError as e:
            logger.debug("Could not switch consent language: %s", e)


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

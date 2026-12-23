"""Group mode (F17): the bot in Telegram groups.

- Answers a legal question when mentioned (@bot), when someone replies to its message, or on ``/savol <text>``.
  Everything else in the group is ignored silently.
- Group admins switch AI answers on and off with ``/savollar``.
- Staff notification groups (ADMIN_GROUP_ID and SystemAccess "group" rows) are left to the other routers.
"""

import logging
from contextlib import suppress

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import (
    JOIN_TRANSITION,
    LEAVE_TRANSITION,
    ChatMemberUpdatedFilter,
    Command,
    CommandObject,
)
from aiogram.types import (
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import consent_texts
from app.bot.i18n import t
from app.db.models.user import User
from app.services import group_service as gs
from app.services.access_service import AccessService
from app.services.ai import law_sources
from app.services.consent_service import ConsentService
from app.services.inquiry_service import InquiryService
from app.services.push_service import today_tashkent
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

router = Router(name="group_router")
_inquiry_service = InquiryService()


async def outside_staff_groups(event: Message | ChatMemberUpdated, session: AsyncSession) -> bool:
    """True for ordinary groups; staff notification groups keep their existing handlers."""
    return event.chat.id not in await AccessService.get_active_group_ids(session)


router.message.filter(F.chat.type.in_(gs.GROUP_CHAT_TYPES), outside_staff_groups)
router.my_chat_member.filter(F.chat.type.in_(gs.GROUP_CHAT_TYPES), outside_staff_groups)

TEXTS: dict[str, dict[str, str]] = {
    "welcome": {
        "uz": (
            "👋 Assalomu alaykum! Men huquqiy yordamchiman.\n\n"
            "Savol berish: xabarda @{bot} deb yozing, mening xabarimga javob (reply) qiling yoki "
            "<code>/savol matn</code>.\n"
            "Guruhda umumiy javob beraman; shaxsiy holat uchun botga alohida yozing.\n\n"
            "Guruh adminlari uchun:\n"
            "/savollar — AI javoblarni yoqish/o'chirish"
        ),
    },
    "usage": {
        "uz": "Savolingizni yozing: <code>/savol matn</code> yoki @{bot} dan keyin.",
        "ru": "Напишите вопрос: <code>/savol текст</code> или после @{bot}.",
    },
    "phone": {
        "uz": "Savol berish uchun avval botda telefon raqamingizni tasdiqlang (bir marta).",
        "ru": "Чтобы задать вопрос, сначала подтвердите номер телефона в боте (один раз).",
    },
    "balance": {
        "uz": "Bepul savollaringiz tugadi. Davom etish uchun botga shaxsiy yozing.",
        "ru": "Бесплатные вопросы закончились. Чтобы продолжить, напишите боту в личку.",
    },
    "limit": {
        "uz": "Bu guruh uchun bugungi savollar limiti tugadi. Savolingizni botga shaxsiy yozing.",
        "ru": "Лимит вопросов для этой группы на сегодня исчерпан. Напишите вопрос боту в личку.",
    },
}


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


def _private_kb(bot_username: str | None) -> InlineKeyboardMarkup | None:
    if not bot_username:
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="💬 Botga shaxsiy yozish", url=f"https://t.me/{bot_username}")]]
    )


async def _is_chat_admin(bot: Bot, chat_id: int, user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id, user_id)
    except TelegramAPIError:
        return False
    return member.status in ("creator", "administrator")


# ---------------------------------------------------------------- membership


@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=JOIN_TRANSITION))
async def on_bot_added(event: ChatMemberUpdated, session: AsyncSession, bot: Bot) -> None:
    await gs.register_group(session, event.chat.id, event.chat.title, event.from_user.id if event.from_user else None)
    me = await bot.me()
    with suppress(TelegramAPIError):
        await bot.send_message(event.chat.id, TEXTS["welcome"]["uz"].format(bot=me.username or ""))


@router.my_chat_member(ChatMemberUpdatedFilter(member_status_changed=LEAVE_TRANSITION))
async def on_bot_removed(event: ChatMemberUpdated, session: AsyncSession) -> None:
    await gs.mark_left(session, event.chat.id)


@router.message(F.migrate_to_chat_id)
async def on_migrated(message: Message, session: AsyncSession) -> None:
    if message.migrate_to_chat_id:
        await gs.migrate_chat(session, message.chat.id, message.migrate_to_chat_id)


# ---------------------------------------------------------------- questions


async def _answer(
    message: Message, session: AsyncSession, bot: Bot, user: User | None, question: str, explicit: bool
) -> None:
    if user is None or message.from_user is None:
        return
    lang = _lang(user)
    me = await bot.me()
    kb = _private_kb(me.username)
    group = await gs.get_group(session, message.chat.id) or await gs.register_group(
        session, message.chat.id, message.chat.title
    )
    if not group.answers_enabled:
        return
    if len(question) < gs.QUESTION_MIN_CHARS:
        if explicit:
            await message.reply(TEXTS["usage"][lang].format(bot=me.username or "bot"))
        return
    if not await ConsentService.has_accepted(session, user):
        await message.reply(consent_texts.MESSAGES[lang]["group"], reply_markup=kb)
        return
    if not UserService.is_lawyer(user) and not user.phone_number:
        await message.reply(TEXTS["phone"][lang], reply_markup=kb)
        return
    if not await UserService.has_questions_available(user, session=session):
        await message.reply(TEXTS["balance"][lang], reply_markup=kb)
        return
    if not await gs.take_answer_slot(session, group, today_tashkent()):
        await message.reply(TEXTS["limit"][lang], reply_markup=kb)
        return

    with suppress(TelegramAPIError):
        await bot.send_chat_action(message.chat.id, "typing")
    try:
        analysis = await gs.answer_question(session, user, question, _inquiry_service)
    except Exception:
        logger.exception("Group answer failed in chat %d", message.chat.id)
        await message.reply(t("error_text_inquiry", lang))
        return
    if analysis.urgent:
        from app.bot.handlers.public.inquiry import notify_admin_high_risk

        await notify_admin_high_risk(bot, user, question, analysis.risk_score)
    footer_html = law_sources.render_html(analysis.sources, lang)
    footer_plain = law_sources.render_plain(analysis.sources, lang)
    try:
        await message.reply(
            gs.format_answer(analysis.response_text, footer_html), reply_markup=kb, parse_mode="HTML"
        )
    except TelegramBadRequest:
        room = gs.ANSWER_MAX_CHARS - (len(footer_plain) + 2 if footer_plain else 0)
        plain = analysis.response_text[:room]
        if footer_plain:
            plain = f"{plain}\n\n{footer_plain}"
        await message.reply(plain, reply_markup=kb, parse_mode=None)


@router.message(Command("savol"))
async def cmd_question(
    message: Message, command: CommandObject, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    await _answer(message, session, bot, user, (command.args or "").strip(), explicit=True)


@router.message(Command("savollar"))
async def cmd_toggle_answers(message: Message, session: AsyncSession, bot: Bot) -> None:
    if message.from_user is None or not await _is_chat_admin(bot, message.chat.id, message.from_user.id):
        await message.reply("Buni faqat guruh adminlari o'zgartira oladi.")
        return
    group = await gs.get_group(session, message.chat.id) or await gs.register_group(
        session, message.chat.id, message.chat.title
    )
    await gs.set_answers_enabled(session, group, not group.answers_enabled)
    await message.reply("✅ AI javoblar yoqildi." if group.answers_enabled else "🔕 AI javoblar o'chirildi.")


# ---------------------------------------------------------------- everything else


@router.message(F.text)
async def on_group_text(message: Message, session: AsyncSession, bot: Bot, user: User | None = None) -> None:
    text = message.text or ""
    if text.startswith("/"):
        return
    me = await bot.me()
    reply_to = message.reply_to_message
    replied_to_bot = bool(reply_to and reply_to.from_user and reply_to.from_user.id == me.id)
    question = gs.extract_question(text, me.username or "", replied_to_bot)
    if question is not None:
        await _answer(message, session, bot, user, question, explicit=not replied_to_bot)


@router.message()
async def on_group_other(message: Message) -> None:
    """Voice, photos, stickers, service messages in ordinary groups: ignore instead of falling through."""

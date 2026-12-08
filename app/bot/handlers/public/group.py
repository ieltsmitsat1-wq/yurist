"""Group mode (F17): the bot in Telegram groups.

- Answers a legal question when mentioned (@bot), when someone replies to its message, or on ``/savol <text>``.
  Everything else in the group is ignored silently.
- Group admins link the group to their HR company (daily attendance report goes to the group) or to their
  teacher group (``/vazifa`` shows the latest homework): ``/ulash``, ``/uzish``. ``/savollar`` switches AI answers.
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
    CallbackQuery,
    ChatMemberUpdated,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.i18n import t
from app.db.models.user import User
from app.services import group_service as gs
from app.services.access_service import AccessService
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
router.callback_query.filter(F.data.startswith("grp:"))

TEXTS: dict[str, dict[str, str]] = {
    "welcome": {
        "uz": (
            "👋 Assalomu alaykum! Men huquqiy yordamchiman.\n\n"
            "Savol berish: xabarda @{bot} deb yozing, mening xabarimga javob (reply) qiling yoki "
            "<code>/savol matn</code>.\n"
            "Guruhda umumiy javob beraman; shaxsiy holat uchun botga alohida yozing.\n\n"
            "Guruh adminlari uchun:\n"
            "/ulash — guruhni korxonangiz yoki ustoz guruhingizga bog'lash\n"
            "/uzish — bog'lanishni olib tashlash\n"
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
    try:
        await message.reply(gs.format_answer(analysis.response_text), reply_markup=kb, parse_mode="HTML")
    except TelegramBadRequest:
        await message.reply(analysis.response_text[: gs.ANSWER_MAX_CHARS], reply_markup=kb, parse_mode=None)


@router.message(Command("savol"))
async def cmd_question(
    message: Message, command: CommandObject, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    await _answer(message, session, bot, user, (command.args or "").strip(), explicit=True)


# ---------------------------------------------------------------- links (group admins)


@router.message(Command("ulash"))
async def cmd_link(message: Message, session: AsyncSession, bot: Bot, user: User | None = None) -> None:
    if user is None or message.from_user is None:
        return
    if not await _is_chat_admin(bot, message.chat.id, message.from_user.id):
        await message.reply("Guruhni faqat guruh adminlari bog'lay oladi.")
        return
    await gs.register_group(session, message.chat.id, message.chat.title)
    targets = await gs.link_targets(session, user)
    if not targets:
        me = await bot.me()
        await message.reply(
            "Bog'lash uchun avval botda korxona (/xodimlar) yoki ustoz guruhi (/ustoz) yarating.",
            reply_markup=_private_kb(me.username),
        )
        return
    rows = [[InlineKeyboardButton(text=x.label, callback_data=f"grp:link:{x.kind}:{x.ref_id}")] for x in targets[:10]]
    await message.reply(
        "Guruhni nimaga bog'laymiz?\n\n"
        "🏢 Korxona — kunlik davomat hisoboti (xodimlar ismi bilan) shu guruhga ham keladi.\n"
        "🎓 Ustoz guruhi — /vazifa oxirgi uy vazifasini ko'rsatadi.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.startswith("grp:link:"))
async def cb_link(callback: CallbackQuery, session: AsyncSession, bot: Bot, user: User | None = None) -> None:
    msg = callback.message
    parts = (callback.data or "").split(":")
    if user is None or not isinstance(msg, Message) or len(parts) != 4 or not parts[3].isdigit():
        await callback.answer()
        return
    if not await _is_chat_admin(bot, msg.chat.id, callback.from_user.id):
        await callback.answer("Faqat guruh adminlari bog'lay oladi.", show_alert=True)
        return
    target = await gs.link_chat(session, msg.chat.id, user, parts[2], int(parts[3]))
    if target is None:
        await callback.answer("Bu sizning korxonangiz yoki guruhingiz emas.", show_alert=True)
        return
    await callback.answer("Bog'landi ✅")
    lines = await gs.describe_links(session, msg.chat.id)
    with suppress(TelegramAPIError):
        await msg.edit_text("✅ Guruh bog'landi:\n" + "\n".join(lines))


@router.message(Command("uzish"))
async def cmd_unlink(message: Message, session: AsyncSession, bot: Bot) -> None:
    if message.from_user is None or not await _is_chat_admin(bot, message.chat.id, message.from_user.id):
        await message.reply("Bog'lanishni faqat guruh adminlari olib tashlay oladi.")
        return
    removed = await gs.unlink_chat(session, message.chat.id)
    await message.reply("Bog'lanish olib tashlandi." if removed else "Bu guruh hech narsaga bog'lanmagan.")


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


@router.message(Command("vazifa"))
async def cmd_homework(message: Message, session: AsyncSession) -> None:
    found = await gs.latest_homework(session, message.chat.id)
    if found is None:
        await message.reply("Bu guruh ustoz guruhiga bog'lanmagan. Ustoz /ulash orqali bog'lay oladi.")
        return
    await message.reply(gs.format_homework(*found))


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

"""Slash commands (/yordam, /menu, /til, /xizmatlar) and the bot's command menu."""

import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import (
    BotCommand,
    BotCommandScopeAllGroupChats,
    BotCommandScopeChat,
    BotCommandScopeDefault,
    Message,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import menu_sections
from app.bot.handlers.public.services import handle_services_menu
from app.bot.keyboards.keyboards import language_selection_kb, main_menu_kb
from app.bot.menu_sections import is_command_open_to_clients, is_visible
from app.core.config import settings
from app.db.models.user import User

logger = logging.getLogger(__name__)

router = Router(name="commands_router")
router.message.filter(F.chat.type == "private")

BOT_COMMANDS: dict[str, list[tuple[str, str]]] = {
    "uz": [
        ("start", "Botni qayta ishga tushirish"),
        ("menu", "Asosiy menyu"),
        ("hujjat", "Hujjat tayyorlash (DOCX)"),
        ("jarima", "Jarimani tahlil qilish"),
        ("hujjatlarim", "Mening hujjatlarim"),
        ("holat", "Ishim holati"),
        ("namunalar", "Ariza namunalari (bepul DOCX)"),
        ("ijtimoiy", "Ijtimoiy yordam va imtiyozlar"),
        ("kodeks", "Kodekslar (Lex.uz, DOCX)"),
        ("murojaat", "Huquqshunosga murojaat"),
        ("test", "Huquqiy testlar"),
        ("reyting", "Testlar reytingi"),
        ("duel", "Test dueli"),
        ("mock", "Mock imtihon"),
        ("xizmatlar", "Xizmatlar va narxlar"),
        ("bildirishnomalar", "Bildirishnomalar: kunlik savol, qonun yangiliklari"),
        ("rozilik", "Foydalanish shartlari va rozilik"),
        ("til", "Tilni o'zgartirish"),
        ("yordam", "Yordam"),
    ],
    "ru": [
        ("start", "Перезапустить бота"),
        ("menu", "Главное меню"),
        ("hujjat", "Составить документ (DOCX)"),
        ("jarima", "Анализ штрафа"),
        ("hujjatlarim", "Мои документы"),
        ("holat", "Статус моего дела"),
        ("namunalar", "Образцы заявлений (бесплатно, DOCX)"),
        ("ijtimoiy", "Социальная помощь и льготы"),
        ("kodeks", "Кодексы (Lex.uz, DOCX)"),
        ("murojaat", "Обратиться к юристу"),
        ("test", "Правовые тесты"),
        ("reyting", "Рейтинг тестов"),
        ("duel", "Дуэль по тестам"),
        ("mock", "Пробный экзамен"),
        ("xizmatlar", "Услуги и цены"),
        ("bildirishnomalar", "Уведомления: вопрос дня, новости законодательства"),
        ("rozilik", "Условия использования и согласие"),
        ("til", "Сменить язык"),
        ("yordam", "Помощь"),
    ],
}

# Shown only in the lawyer's own chat (TZ F6).
LAWYER_COMMANDS: list[tuple[str, str]] = [
    ("sozlash", "Bot javoblarini sinash va o'rgatish"),
    ("tahlil", "Ish tahlili (delo materiallari)"),
    ("etiroz", "Qarshi tomon hujjati + e'tiroz DOCX"),
    ("majlis", "Sud majlisiga tayyorgarlik"),
    ("muddat", "Muddat eslatmasi qo'shish"),
    ("muddatlar", "Muddatlar ro'yxati"),
]

# Shown in groups the bot was added to (TZ F17).
GROUP_COMMANDS: list[tuple[str, str]] = [
    ("savol", "Huquqiy savol berish"),
    ("savollar", "AI javoblarni yoqish/o'chirish (adminlar)"),
]

# (section key, line) pairs; lines of sections hidden from the viewer are left out.
HELP_LINES: dict[str, list[tuple[str, str]]] = {
    "uz": [
        ("question", "💬 <b>Yuridik savol</b> — savolingizni matn yoki ovoz bilan yozing."),
        ("audit", "📑 <b>Hujjat auditi</b> — shartnomani (PDF/Word) yuboring, xavflarni ko'rsatamiz."),
        ("draft", "📝 <b>Hujjat tayyorlash</b> — ariza, shikoyat, da'vo loyihasi DOCX shaklida (/hujjat)."),
        ("templates", "📄 <b>Ariza namunalari</b> — tayyor namunalar DOCX shaklida, bepul (/namunalar)."),
        ("codes", "📚 <b>Kodekslar</b> — amaldagi kodekslar: Lex.uz havolasi va DOCX (/kodeks)."),
        ("fines", "🚦 <b>Jarimalar</b> — jarima qarorini tahlil qilish va shikoyat (/jarima)."),
        ("my_docs", "🗂 <b>Mening hujjatlarim</b> — yuborgan va olgan fayllaringiz (/hujjatlarim)."),
        ("case_status", "📂 <b>Ishim holati</b> — ishingiz bosqichi, sud sanasi va to'lovlar (/holat)."),
        ("services", "💼 <b>Xizmatlar</b> — huquqshunos xizmatlari va narxlari (/xizmatlar)."),
        ("social_help", "🤝 <b>Ijtimoiy yordam</b> — xotin-qizlar, yoshlar, kam ta'minlangan oilalar, nogironligi borlar va ishsizlar uchun davlat yordami (/ijtimoiy)."),
    ],
    "ru": [
        ("question", "💬 <b>Правовой вопрос</b> — напишите текстом или голосом."),
        ("audit", "📑 <b>Аудит документа</b> — отправьте договор (PDF/Word), покажем риски."),
        ("draft", "📝 <b>Составить документ</b> — заявление, жалоба, иск в формате DOCX (/hujjat)."),
        ("templates", "📄 <b>Образцы заявлений</b> — готовые образцы в DOCX, бесплатно (/namunalar)."),
        ("codes", "📚 <b>Кодексы</b> — действующие кодексы: ссылка на Lex.uz и DOCX (/kodeks)."),
        ("fines", "🚦 <b>Штрафы</b> — анализ постановления и жалоба (/jarima)."),
        ("my_docs", "🗂 <b>Мои документы</b> — отправленные и полученные файлы (/hujjatlarim)."),
        ("case_status", "📂 <b>Статус моего дела</b> — этап дела, дата заседания и оплаты (/holat)."),
        ("services", "💼 <b>Услуги</b> — услуги юриста и цены (/xizmatlar)."),
        ("social_help", "🤝 <b>Социальная помощь</b> — господдержка женщин, молодёжи, малообеспеченных семей, людей с инвалидностью и безработных (/ijtimoiy)."),
    ],
}
HELP_HEADER = {"uz": "ℹ️ <b>Bot imkoniyatlari</b>", "ru": "ℹ️ <b>Возможности бота</b>"}
HELP_FOOTER = {
    "uz": "Istalgan vaqtda /menu — asosiy menyuga qaytish.",
    "ru": "В любой момент /menu — вернуться в главное меню.",
}


def help_text(lang: str) -> str:
    """Help message listing only the sections the current viewer can see."""
    lines = [line for key, line in HELP_LINES[lang] if is_visible(key)]
    return f"{HELP_HEADER[lang]}\n\n" + "\n".join(lines) + f"\n\n{HELP_FOOTER[lang]}"


def client_commands(lang: str) -> list[tuple[str, str]]:
    """Slash commands for the clients' command menu, without switched-off sections."""
    return [(c, d) for c, d in BOT_COMMANDS[lang] if is_command_open_to_clients(c)]


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


@router.message(Command("yordam", "help"))
async def handle_help(message: Message, user: User | None = None) -> None:
    lang = _lang(user)
    await message.answer(help_text(lang), reply_markup=main_menu_kb(lang))


@router.message(Command("menu"))
async def handle_menu(message: Message, user: User | None = None) -> None:
    lang = _lang(user)
    text = "🏠 Asosiy menyu:" if lang == "uz" else "🏠 Главное меню:"
    await message.answer(text, reply_markup=main_menu_kb(lang))


@router.message(Command("til"))
async def handle_language(message: Message) -> None:
    await message.answer(
        "Muloqot tilini tanlang:\nВыберите язык общения:", reply_markup=language_selection_kb()
    )


@router.message(Command("xizmatlar"))
async def handle_services_command(
    message: Message, session: AsyncSession, user: User | None = None
) -> None:
    await handle_services_menu(message, session, user)


async def setup_bot_commands(bot: Bot) -> None:
    """Publish the slash-command menu for Uzbek (default) and Russian clients.

    Client menus leave out sections switched off in the admin panel; lawyers keep every command.
    Call again after the switches change.
    """
    await _refresh_menu_snapshot()
    for lang in BOT_COMMANDS:
        bot_commands = [BotCommand(command=c, description=d) for c, d in client_commands(lang)]
        try:
            await bot.set_my_commands(
                bot_commands,
                scope=BotCommandScopeDefault(),
                language_code=None if lang == "uz" else lang,
            )
        except Exception as e:  # noqa: BLE001
            logger.warning("Could not set bot commands (%s): %s", lang, e)

    try:
        await bot.set_my_commands(
            [BotCommand(command=c, description=d) for c, d in GROUP_COMMANDS],
            scope=BotCommandScopeAllGroupChats(),
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not set group commands: %s", e)

    for chat_id in _staff_chat_ids():
        await set_member_commands(bot, chat_id, is_staff=True)


def staff_commands() -> list[BotCommand]:
    """Command menu of lawyers and admins: their tools plus every client command."""
    return [BotCommand(command=c, description=d) for c, d in LAWYER_COMMANDS + BOT_COMMANDS["uz"]]


async def set_member_commands(bot: Bot, chat_id: int, *, is_staff: bool) -> None:
    """Give a person the staff command menu, or drop their own menu so the client default applies."""
    scope = BotCommandScopeChat(chat_id=chat_id)
    try:
        if is_staff:
            await bot.set_my_commands(staff_commands(), scope=scope)
        else:
            await bot.delete_my_commands(scope=scope)
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not update command menu for %s: %s", chat_id, e)


async def _refresh_menu_snapshot() -> None:
    """Load the admin's section switches before building command menus."""
    try:
        from app.db.session import AsyncSessionLocal
        from app.services.bot_menu_service import BotMenuService

        async with AsyncSessionLocal() as session:
            await BotMenuService.refresh_snapshot(session)
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not load bot menu switches for command menu: %s", e)


def _staff_chat_ids() -> list[int]:
    """Private chats of lawyers and admins (from the snapshot), plus the .env lawyer."""
    ids = {i for i in menu_sections.team_member_ids() if i > 0}
    if settings.LAWYER_TELEGRAM_ID:
        ids.add(int(settings.LAWYER_TELEGRAM_ID))
    return sorted(ids)

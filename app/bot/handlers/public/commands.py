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

from app.bot.handlers.public.services import handle_services_menu
from app.bot.keyboards.keyboards import language_selection_kb, main_menu_kb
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
        ("murojaat", "Huquqshunosga murojaat"),
        ("test", "Huquqiy testlar"),
        ("reyting", "Testlar reytingi"),
        ("duel", "Test dueli"),
        ("mock", "Mock imtihon"),
        ("xizmatlar", "Xizmatlar va narxlar"),
        ("moliya", "Moliya: kirim, chiqim, qarzlar"),
        ("soliq", "Soliq maslahatchisi"),
        ("xodimlar", "Xodimlar: topshiriq, davomat, KPI"),
        ("jobish", "Jobish: ish yoki xodim topish"),
        ("investor", "Investor va hamkor topish"),
        ("ustozlar", "Ustoz topish va guruhlarim"),
        ("ustoz", "Ustoz paneli: guruhlar, davomat"),
        ("jadval", "Universitet dars jadvalim"),
        ("talaba", "Universitet guruhiga qo'shilish"),
        ("universitet", "Universitetni ulash (koordinator)"),
        ("bildirishnomalar", "Kunlik savol va «Bilasizmi?» sozlamalari"),
        ("til", "Tilni o'zgartirish"),
        ("yordam", "Yordam"),
    ],
    "ru": [
        ("start", "Перезапустить бота"),
        ("menu", "Главное меню"),
        ("hujjat", "Составить документ (DOCX)"),
        ("jarima", "Анализ штрафа"),
        ("hujjatlarim", "Мои документы"),
        ("murojaat", "Обратиться к юристу"),
        ("test", "Правовые тесты"),
        ("reyting", "Рейтинг тестов"),
        ("duel", "Дуэль по тестам"),
        ("mock", "Пробный экзамен"),
        ("xizmatlar", "Услуги и цены"),
        ("moliya", "Финансы: доходы, расходы, долги"),
        ("soliq", "Налоговый консультант"),
        ("xodimlar", "Сотрудники: задачи, посещаемость, KPI"),
        ("jobish", "Jobish: работа и сотрудники"),
        ("investor", "Инвесторы и партнёры"),
        ("ustozlar", "Найти учителя и мои группы"),
        ("ustoz", "Панель учителя: группы, посещаемость"),
        ("jadval", "Моё расписание в университете"),
        ("talaba", "Вступить в группу университета"),
        ("universitet", "Подключить университет (координатор)"),
        ("bildirishnomalar", "Настройки вопроса дня и «Знаете ли вы?»"),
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
    ("vazifa", "Oxirgi uy vazifasi (ustoz guruhi)"),
    ("ulash", "Guruhni korxona yoki ustoz guruhiga bog'lash"),
    ("uzish", "Bog'lanishni olib tashlash"),
    ("savollar", "AI javoblarni yoqish/o'chirish (adminlar)"),
]

HELP_TEXT = {
    "uz": (
        "ℹ️ <b>Bot imkoniyatlari</b>\n\n"
        "💬 <b>Yuridik savol</b> — savolingizni matn yoki ovoz bilan yozing.\n"
        "📑 <b>Hujjat auditi</b> — shartnomani (PDF/Word) yuboring, xavflarni ko'rsatamiz.\n"
        "📝 <b>Hujjat tayyorlash</b> — ariza, shikoyat, da'vo loyihasi DOCX shaklida (/hujjat).\n"
        "🚦 <b>Jarimalar</b> — jarima qarorini tahlil qilish va shikoyat (/jarima).\n"
        "🗂 <b>Mening hujjatlarim</b> — yuborgan va olgan fayllaringiz (/hujjatlarim).\n"
        "💼 <b>Xizmatlar</b> — huquqshunos xizmatlari va narxlari (/xizmatlar).\n\n"
        "Istalgan vaqtda /menu — asosiy menyuga qaytish."
    ),
    "ru": (
        "ℹ️ <b>Возможности бота</b>\n\n"
        "💬 <b>Правовой вопрос</b> — напишите текстом или голосом.\n"
        "📑 <b>Аудит документа</b> — отправьте договор (PDF/Word), покажем риски.\n"
        "📝 <b>Составить документ</b> — заявление, жалоба, иск в формате DOCX (/hujjat).\n"
        "🚦 <b>Штрафы</b> — анализ постановления и жалоба (/jarima).\n"
        "🗂 <b>Мои документы</b> — отправленные и полученные файлы (/hujjatlarim).\n"
        "💼 <b>Услуги</b> — услуги юриста и цены (/xizmatlar).\n\n"
        "В любой момент /menu — вернуться в главное меню."
    ),
}


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


@router.message(Command("yordam", "help"))
async def handle_help(message: Message, user: User | None = None) -> None:
    lang = _lang(user)
    await message.answer(HELP_TEXT[lang], reply_markup=main_menu_kb(lang))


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
    """Publish the slash-command menu for Uzbek (default) and Russian clients."""
    for lang, commands in BOT_COMMANDS.items():
        bot_commands = [BotCommand(command=c, description=d) for c, d in commands]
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

    lawyer_commands = [
        BotCommand(command=c, description=d) for c, d in LAWYER_COMMANDS + BOT_COMMANDS["uz"]
    ]
    for chat_id in await _lawyer_chat_ids():
        try:
            await bot.set_my_commands(lawyer_commands, scope=BotCommandScopeChat(chat_id=chat_id))
        except Exception as e:  # noqa: BLE001
            logger.warning("Could not set lawyer commands for %s: %s", chat_id, e)


async def _lawyer_chat_ids() -> list[int]:
    """The .env lawyer plus everyone marked as lawyer in the CRM."""
    ids: set[int] = set()
    if settings.LAWYER_TELEGRAM_ID:
        ids.add(int(settings.LAWYER_TELEGRAM_ID))
    try:
        from app.db.session import AsyncSessionLocal
        from app.services.access_service import AccessService

        async with AsyncSessionLocal() as session:
            ids.update(await AccessService.get_active_lawyer_ids(session))
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not load CRM lawyers for command menu: %s", e)
    return sorted(ids)

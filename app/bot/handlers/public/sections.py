"""«Boshqa bo'limlar» hub: one main-menu button that opens the newer sections.

Each inline button calls the section's own entry handler, so the hub adds no logic of its own.
"""

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.public import finance, hr, investor, jobs, teacher, university
from app.bot.keyboards.keyboards import MENU_SECTIONS
from app.db.models.user import User

router = Router(name="sections_router")
router.message.filter(F.chat.type == "private")

HUB_TEXT: dict[str, str] = {
    "uz": (
        "🧩 <b>Boshqa bo'limlar</b>\n\n"
        "💰 Moliya — kirim, chiqim, qarzlar daftari\n"
        "🏢 Xodimlar — topshiriq, davomat, KPI\n"
        "💼 Jobish — ish yoki xodim topish\n"
        "🤝 Investor — investor va hamkor topish\n"
        "👨‍🏫 Ustozlar — ustoz topish, guruhlarim\n"
        "🏛 Universitet — dars jadvali va davomat\n"
        "💼 Soliq maslahatchisi — soliq rejimi va savollar"
    ),
    "ru": (
        "🧩 <b>Другие разделы</b>\n\n"
        "💰 Финансы — доходы, расходы, долги\n"
        "🏢 Сотрудники — задачи, посещаемость, KPI\n"
        "💼 Jobish — работа и сотрудники\n"
        "🤝 Инвесторы — инвесторы и партнёры\n"
        "👨‍🏫 Учителя — найти учителя, мои группы\n"
        "🏛 Университет — расписание и посещаемость\n"
        "💼 Налоговый консультант — режимы и вопросы по налогам\n\n"
        "Сами разделы пока на узбекском."
    ),
}

BUTTONS: dict[str, list[list[tuple[str, str]]]] = {
    "uz": [
        [("💰 Moliya", "sec:fin"), ("🏢 Xodimlar", "sec:hr")],
        [("💼 Jobish", "sec:job"), ("🤝 Investor", "sec:inv")],
        [("👨‍🏫 Ustozlar", "sec:tch"), ("🏛 Universitet jadvali", "sec:uni")],
        [("🧑‍🏫 Men ustozman", "sec:tchp"), ("🏛 Universitet koordinatori", "sec:unip")],
        [("💼 Soliq maslahatchisi", "tax:home")],  # handled by tax_router
    ],
    "ru": [
        [("💰 Финансы", "sec:fin"), ("🏢 Сотрудники", "sec:hr")],
        [("💼 Jobish", "sec:job"), ("🤝 Инвесторы", "sec:inv")],
        [("👨‍🏫 Учителя", "sec:tch"), ("🏛 Расписание вуза", "sec:uni")],
        [("🧑‍🏫 Я учитель", "sec:tchp"), ("🏛 Координатор вуза", "sec:unip")],
        [("💼 Налоговый консультант", "tax:home")],  # handled by tax_router
    ],
}


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


def hub_kb(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=text, callback_data=data) for text, data in row] for row in BUTTONS[lang]
        ]
    )


@router.message(F.text.in_(set(MENU_SECTIONS.values())))
async def handle_hub(message: Message, user: User | None = None) -> None:
    lang = _lang(user)
    await message.answer(HUB_TEXT[lang], reply_markup=hub_kb(lang))


@router.callback_query(F.data.regexp(r"^sec:(fin|hr|job|inv|tch|tchp|uni|unip)$"))
async def cb_open_section(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    message = callback.message
    if user is None or not isinstance(message, Message):
        await callback.answer()
        return
    await callback.answer()
    await state.clear()
    key = (callback.data or "").split(":", 1)[1]
    if key == "fin":
        await finance.handle_finance_menu(message, session, user)
    elif key == "hr":
        await hr.handle_hr_menu(message, session, user)
    elif key == "job":
        await jobs.handle_jobs_menu(message, state)
    elif key == "inv":
        await investor.handle_investor_menu(message, state, session, user)
    elif key == "tch":
        await teacher.handle_student_menu(message, state)
    elif key == "tchp":
        await teacher.handle_teacher_panel(message, state, session, user)
    elif key == "uni":
        await university.handle_my_schedule(message, session, user)
    else:
        await university.handle_panel(message, state, session, user)

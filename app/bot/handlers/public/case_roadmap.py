"""«🧭 Mening ishim»: problem -> roadmap -> draft the document / find the court / a lawyer."""

import html
import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.public import courts
from app.bot.handlers.public.drafting import (
    finish_drafting,
    legal_context,
    message_text,
    plan_and_ask,
)
from app.bot.handlers.public.inquiry import _check_preconditions
from app.bot.menu_sections import MENU_CASE
from app.bot.states import CaseRoadmapStates
from app.db.models.user import User
from app.services import courts_sheet as cs
from app.services.ai.case_roadmap import NO_DEADLINE, CaseRoadmap, CaseRoadmapService
from app.services.chat_service import ChatService
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

router = Router(name="case_roadmap_router")
router.message.filter(F.chat.type == "private")

_service: CaseRoadmapService | None = None

TEXTS: dict[str, dict[str, str]] = {
    "ask": {
        "uz": (
            "🧭 <b>Mening ishim</b>\n\n"
            "Muammoingizni oddiy so'z bilan yozing yoki ovozli xabar yuboring. Men sizga "
            "qadamma-qadam yo'l xaritasi tuzib beraman: nima qilish, qaysi hujjatlar kerak, "
            "qaysi sudga borish.\n\n"
            "Masalan: <i>«Ishdan ogohlantirmasdan bo'shatishdi, 2 oylik maoshni bermayapti»</i>"
        ),
        "ru": (
            "🧭 <b>Моё дело</b>\n\n"
            "Опишите проблему простыми словами или отправьте голосовое. Я составлю пошаговую "
            "дорожную карту: что делать, какие документы нужны, в какой суд обращаться.\n\n"
            "Например: <i>«Уволили без предупреждения, не выплачивают зарплату за 2 месяца»</i>"
        ),
    },
    "thinking": {"uz": "⏳ Ishingizni tahlil qilyapman...", "ru": "⏳ Анализирую ваше дело..."},
    "steps": {"uz": "Qadamlar", "ru": "Шаги"},
    "documents": {"uz": "Tayyorlab qo'ying", "ru": "Подготовьте"},
    "deadline": {"uz": "Muddat", "ru": "Срок"},
    "court": {"uz": "Sud", "ru": "Суд"},
    "disclaimer": {
        "uz": "ℹ️ Bu AI tuzgan umumiy yo'l xaritasi, yuridik xulosa emas. Muhim qadamdan oldin huquqshunos bilan maslahatlashing.",
        "ru": "ℹ️ Это общая дорожная карта от ИИ, а не юридическое заключение. Перед важным шагом посоветуйтесь с юристом.",
    },
    "btn_draft": {"uz": "📝 Hujjatni tayyorlash", "ru": "📝 Подготовить документ"},
    "btn_court": {"uz": "⚖️ Sudni topish", "ru": "⚖️ Найти суд"},
    "btn_lawyer": {"uz": "👤 Huquqshunosga murojaat", "ru": "👤 Обратиться к юристу"},
    "stale": {
        "uz": "Bu yo'l xaritasi eskirgan. «🧭 Mening ishim» bo'limidan qaytadan boshlang.",
        "ru": "Эта дорожная карта устарела. Начните заново в разделе «🧭 Моё дело».",
    },
    "error": {
        "uz": "Yo'l xaritasini tuzishda xatolik yuz berdi. Birozdan so'ng qayta urinib ko'ring.",
        "ru": "Не удалось составить дорожную карту. Попробуйте чуть позже.",
    },
    "need_text": {
        "uz": "Iltimos, matn yoki ovozli xabar yuboring.",
        "ru": "Пожалуйста, отправьте текст или голосовое сообщение.",
    },
}


def tr(key: str, lang: str) -> str:
    return TEXTS[key]["ru" if lang == "ru" else "uz"]


def get_service() -> CaseRoadmapService:
    global _service
    if _service is None:
        _service = CaseRoadmapService()
    return _service


def format_roadmap(roadmap: CaseRoadmap, lang: str) -> str:
    """HTML text of the roadmap; every model-written string is escaped."""
    esc = html.escape
    lines = [f"🧭 <b>{esc(roadmap.title)}</b>", "", f"<b>{tr('steps', lang)}:</b>"]
    lines += [f"{i}. {esc(s)}" for i, s in enumerate(roadmap.steps, 1)]
    if roadmap.documents:
        lines += ["", f"<b>📎 {tr('documents', lang)}:</b>"]
        lines += [f"• {esc(d)}" for d in roadmap.documents]
    deadline = roadmap.deadline or NO_DEADLINE["ru" if lang == "ru" else "uz"]
    lines += ["", f"<b>⏰ {tr('deadline', lang)}:</b> {esc(deadline)}"]
    if roadmap.court_type:
        lines.append(f"<b>⚖️ {tr('court', lang)}:</b> {esc(roadmap.court_type)}")
    lines += ["", f"<i>{tr('disclaimer', lang)}</i>"]
    return "\n".join(lines)


def roadmap_kb(roadmap: CaseRoadmap, court_index: int | None, lang: str) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if roadmap.draft_request:
        rows.append([InlineKeyboardButton(text=tr("btn_draft", lang), callback_data="case:draft")])
    if court_index is not None:
        rows.append([InlineKeyboardButton(text=tr("btn_court", lang), callback_data=f"case:court:{court_index}")])
    rows.append([InlineKeyboardButton(text=tr("btn_lawyer", lang), callback_data="lreq:start")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(Command("ishim"))
@router.message(F.text.in_(set(MENU_CASE.values())))
async def handle_case_entry(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    if not await _check_preconditions(message, user, session=session):
        return
    await state.clear()
    await state.set_state(CaseRoadmapStates.waiting_problem)
    await message.answer(tr("ask", user.language if user else "uz"))


@router.message(CaseRoadmapStates.waiting_problem, F.text | F.voice)
async def handle_case_problem(
    message: Message, state: FSMContext, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    if not user:
        return
    lang = user.language
    problem = await message_text(message, bot, lang)
    if not problem:
        return
    await message.answer(tr("thinking", lang))
    await bot.send_chat_action(chat_id=message.chat.id, action="typing")
    court_types = cs.court_types(await cs.load_courts())
    try:
        context = await legal_context(problem, session)
        roadmap = await get_service().build(problem, lang, court_types, legal_context=context)
    except Exception as e:  # noqa: BLE001
        logger.error("Case roadmap failed: %s", e)
        await state.clear()
        await message.answer(tr("error", lang))
        return
    if not roadmap.steps:
        await state.clear()
        await message.answer(tr("error", lang))
        return

    # Left without a state so other sections work; the buttons read this data back.
    await state.set_state(None)
    await state.set_data({"case_draft_request": roadmap.draft_request})
    court_index = court_types.index(roadmap.court_type) if roadmap.court_type else None
    await message.answer(format_roadmap(roadmap, lang), reply_markup=roadmap_kb(roadmap, court_index, lang))
    await UserService.decrement_question(session, user)
    await ChatService.log_message(
        session=session,
        user_id=user.id,
        telegram_id=user.telegram_id,
        sender_type="bot",
        text=f"🧭 Yo'l xaritasi: {roadmap.title}",
        message_type="text",
    )


@router.message(CaseRoadmapStates.waiting_problem)
async def handle_case_unsupported(message: Message, user: User | None = None) -> None:
    await message.answer(tr("need_text", user.language if user else "uz"))


@router.callback_query(F.data == "case:draft")
async def handle_case_draft(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    await callback.answer()
    message = callback.message
    if not user or not isinstance(message, Message):
        return
    request = str((await state.get_data()).get("case_draft_request") or "")
    if not request:
        await message.answer(tr("stale", user.language))
        return
    if not await _check_preconditions(message, user, session=session):
        return
    try:
        plan = await plan_and_ask(message, state, bot, user, request, session)
    except Exception as e:  # noqa: BLE001
        logger.error("Document planning from roadmap failed: %s", e)
        await state.clear()
        await message.answer(tr("error", user.language))
        return
    if not plan.questions:
        await finish_drafting(message, state, session, bot, user, answers="")


@router.callback_query(F.data.regexp(r"^case:court:\d+$"))
async def handle_case_court(callback: CallbackQuery, user: User | None = None) -> None:
    lang = courts._lang(user)
    message = callback.message
    view = None
    all_courts = await cs.load_courts()
    if all_courts:
        view = courts.type_view(all_courts, int((callback.data or "").rsplit(":", 1)[1]), lang)
    if view is None or not isinstance(message, Message):
        await callback.answer(tr("stale", lang), show_alert=True)
        return
    await callback.answer()
    await message.answer(view[0], reply_markup=view[1])

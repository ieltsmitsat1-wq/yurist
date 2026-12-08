"""TZ F10: tax advisor — category → question (text/voice) → short profile once → AI answer."""

import html
import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.public.drafting import legal_context, message_text
from app.bot.handlers.public.inquiry import _check_preconditions, _send_safe_response
from app.db.models.user import User
from app.services import tax_service as ts
from app.services.ai.tax_advisor import TaxAdvisorService
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

router = Router(name="tax_router")
router.message.filter(F.chat.type == "private")


class TaxStates(StatesGroup):
    waiting_question = State()
    waiting_age = State()
    waiting_region = State()


TEXTS: dict[str, dict[str, str]] = {
    "home": {
        "uz": "💼 <b>Soliq maslahatchisi</b>\n\nMos soliq rejimini tanlash, soliqni qonuniy kamaytirish "
        "yo'llari, taxminiy hisob va risklar.\n{limit}\n\nToifani tanlang:",
        "ru": "💼 <b>Налоговый консультант</b>\n\nВыбор подходящего режима, законные способы снизить "
        "налог, примерный расчёт и риски.\n{limit}\n\nВыберите категорию:",
    },
    "how": {"uz": "❓ Qanday ishlaydi?", "ru": "❓ Как это работает?"},
    "how_text": {
        "uz": "1) Toifani tanlang.\n2) Vaziyatingizni yozing yoki ovozli xabar yuboring: faoliyat turi, "
        "taxminiy oylik daromad, xodimlar soni.\n3) Birinchi savoldan keyin yosh va hududingizni "
        "so'raymiz (bir marta).\n4) Javobda rejimlar solishtiruvi, taxminiy hisob, risklar va keyingi "
        "qadam bo'ladi. Stavkalar faqat qonun matnidan olinadi; topilmasa, tekshirish kerakligini aytamiz.",
        "ru": "1) Выберите категорию.\n2) Опишите ситуацию текстом или голосом: вид деятельности, "
        "примерный доход в месяц, число сотрудников.\n3) После первого вопроса спросим возраст и регион "
        "(один раз).\n4) В ответе — сравнение режимов, примерный расчёт, риски и следующий шаг. Ставки "
        "берём только из текста закона; если не нашли — скажем, что их нужно проверить.",
    },
    "ask": {
        "uz": "<b>{category}</b>\n\nVaziyatingizni yozing yoki ovozli xabar yuboring. Masalan: faoliyat "
        "turi, oylik daromad, xodimlar soni va nimani bilmoqchisiz.",
        "ru": "<b>{category}</b>\n\nОпишите ситуацию текстом или голосом: вид деятельности, доход в "
        "месяц, число сотрудников и что хотите узнать.",
    },
    "limit_left": {"uz": "📊 Bugun: {left} ta bepul savol qoldi", "ru": "📊 Сегодня осталось бесплатных вопросов: {left}"},
    "limit_none": {"uz": "📊 Savollar: cheksiz", "ru": "📊 Вопросы: без ограничений"},
    "limit_over": {
        "uz": "Bugungi {n} ta bepul savol tugadi. Ertaga yana yozishingiz mumkin.",
        "ru": "Бесплатные вопросы на сегодня ({n}) закончились. Можно написать завтра.",
    },
    "ask_age": {"uz": "Javobni aniqroq qilish uchun yoshingizni yozing (raqam bilan):", "ru": "Чтобы ответ был точнее, напишите ваш возраст (числом):"},
    "bad_age": {"uz": "Yoshni {min}–{max} oralig'ida raqam bilan yozing.", "ru": "Напишите возраст числом от {min} до {max}."},
    "ask_region": {"uz": "Hududingizni tanlang:", "ru": "Выберите регион:"},
    "thinking": {"uz": "⏳ Hisoblayapman, bir daqiqagacha vaqt olishi mumkin...", "ru": "⏳ Считаю, это может занять до минуты..."},
    "error": {"uz": "Javob tayyorlashda xatolik yuz berdi. Qayta urinib ko'ring.", "ru": "Не удалось подготовить ответ. Попробуйте ещё раз."},
    "need_text": {"uz": "Savolni matn yoki ovozli xabar bilan yuboring.", "ru": "Отправьте вопрос текстом или голосом."},
    "more": {"uz": "✍️ Yana savol", "ru": "✍️ Ещё вопрос"},
    "other": {"uz": "🔁 Boshqa mavzu", "ru": "🔁 Другая тема"},
}


def tr(key: str, lang: str, **kwargs: object) -> str:
    text = TEXTS[key]["ru" if lang == "ru" else "uz"]
    return text.format(**kwargs) if kwargs else text


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


def _unlimited(user: User) -> bool:
    return bool(UserService.is_lawyer(user) or user.is_subscribed)


_advisor: TaxAdvisorService | None = None


def get_advisor() -> TaxAdvisorService:
    global _advisor
    if _advisor is None:
        _advisor = TaxAdvisorService()
    return _advisor


async def _home(message: Message, session: AsyncSession, user: User, state: FSMContext) -> None:
    await state.clear()
    lang = _lang(user)
    left = ts.questions_left(await ts.questions_today(session, user.id), _unlimited(user))
    limit = tr("limit_none", lang) if left is None else tr("limit_left", lang, left=left)
    rows = [
        [InlineKeyboardButton(text=names[lang], callback_data=f"tax:c:{key}")]
        for key, names in ts.CATEGORIES.items()
    ]
    rows.append([InlineKeyboardButton(text=tr("how", lang), callback_data="tax:how")])
    await message.answer(tr("home", lang, limit=limit), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.message(Command("soliq"))
async def handle_tax_command(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    if user:
        await _home(message, session, user, state)


@router.callback_query(F.data == "tax:home")
async def handle_tax_home(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    await callback.answer()
    if user and isinstance(callback.message, Message):
        await _home(callback.message, session, user, state)


@router.callback_query(F.data == "tax:how")
async def handle_tax_how(callback: CallbackQuery, user: User | None = None) -> None:
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(tr("how_text", _lang(user)))


@router.callback_query(F.data.regexp(r"^tax:c:(company|self|person)$"))
async def handle_tax_category(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    await callback.answer()
    if not callback.data or not isinstance(callback.message, Message):
        return
    lang = _lang(user)
    category = callback.data.rsplit(":", 1)[1]
    await state.set_state(TaxStates.waiting_question)
    await state.update_data(tax_category=category)
    await callback.message.answer(tr("ask", lang, category=ts.CATEGORIES[category][lang]))


def _after_kb(category: str, lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=tr("more", lang), callback_data=f"tax:c:{category}"),
                InlineKeyboardButton(text=tr("other", lang), callback_data="tax:home"),
            ]
        ]
    )


async def _answer(
    message: Message, state: FSMContext, session: AsyncSession, user: User, question: str, category: str
) -> None:
    lang = _lang(user)
    profile = await ts.get_profile(session, user.id)
    profile_text = f"{profile.age} yosh, {profile.region}" if profile else "ma'lumot yo'q"
    await message.answer(tr("thinking", lang))
    try:
        context = await legal_context(f"soliq {question[:1200]}", session)
        answer = await get_advisor().answer(
            question, ts.CATEGORIES[category]["uz"], profile_text, lang, legal_context=context
        )
    except Exception as e:  # noqa: BLE001
        logger.error("Tax advisor failed: %s", e)
        await message.answer(tr("error", lang))
        return
    await ts.log_question(session, user.id, category, question, answer)
    await state.set_state(TaxStates.waiting_question)
    await state.update_data(tax_category=category, tax_pending=None)
    await _send_safe_response(message, answer, reply_markup=_after_kb(category, lang))


@router.message(TaxStates.waiting_question)
async def handle_tax_question(
    message: Message, state: FSMContext, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    if not user:
        return
    lang = _lang(user)
    question = await message_text(message, bot, lang)
    if not question:
        await message.answer(tr("need_text", lang))
        return
    used = await ts.questions_today(session, user.id)
    if ts.questions_left(used, _unlimited(user)) == 0:
        await message.answer(tr("limit_over", lang, n=ts.FREE_DAILY_QUESTIONS))
        return
    if not await _check_preconditions(message, user, session=session):
        return
    category = str((await state.get_data()).get("tax_category") or "person")
    if await ts.get_profile(session, user.id) is None:
        await state.update_data(tax_pending=question)
        await state.set_state(TaxStates.waiting_age)
        await message.answer(tr("ask_age", lang))
        return
    await _answer(message, state, session, user, question, category)


@router.message(TaxStates.waiting_age, F.text)
async def handle_tax_age(message: Message, state: FSMContext, user: User | None = None) -> None:
    lang = _lang(user)
    age = ts.parse_age(message.text or "")
    if age is None:
        await message.answer(tr("bad_age", lang, min=ts.MIN_AGE, max=ts.MAX_AGE))
        return
    await state.update_data(tax_age=age)
    await state.set_state(TaxStates.waiting_region)
    rows = [
        [
            InlineKeyboardButton(text=ts.REGIONS[i], callback_data=f"tax:r:{i}")
            for i in range(start, min(start + 2, len(ts.REGIONS)))
        ]
        for start in range(0, len(ts.REGIONS), 2)
    ]
    await message.answer(tr("ask_region", lang), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(TaxStates.waiting_region, F.data.regexp(r"^tax:r:\d+$"))
async def handle_tax_region(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    await callback.answer()
    if not user or not callback.data or not isinstance(callback.message, Message):
        return
    idx = int(callback.data.rsplit(":", 1)[1])
    data = await state.get_data()
    if idx >= len(ts.REGIONS) or not data.get("tax_age"):
        return
    await ts.save_profile(session, user.id, int(data["tax_age"]), ts.REGIONS[idx])
    try:
        await callback.message.edit_text(f"📍 {html.escape(ts.REGIONS[idx])}")
    except Exception as e:  # noqa: BLE001
        logger.debug("Could not edit region message: %s", e)
    pending = data.get("tax_pending")
    category = str(data.get("tax_category") or "person")
    if pending:
        await _answer(callback.message, state, session, user, str(pending), category)
    else:
        await state.set_state(TaxStates.waiting_question)

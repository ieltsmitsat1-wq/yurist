"""TZ F12.3 duels (random opponent / friend by code) and F12.6 timed mock exams."""

import html
import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.public.quiz import _send_current
from app.db.models.quiz import DUEL_WAITING, QUIZ_OPTIONS, QuizMock, QuizQuestion
from app.db.models.user import User
from app.services import quiz_arena_service as arena
from app.services import quiz_service as qs
from app.services.org_settings_service import OrgSettingsService
from app.services.payment_service import PaymentService
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

router = Router(name="quiz_arena_router")
router.message.filter(F.chat.type == "private")

TEXTS: dict[str, dict[str, str]] = {
    "duel_home": {
        "uz": "⚔️ <b>Duel</b>\n\nIkkala o'yinchi bir xil {size} ta savolga javob beradi, ko'proq "
        "to'g'ri topgan g'olib. Har kim o'ziga qulay vaqtda yechadi.\n{limit}",
        "ru": "⚔️ <b>Дуэль</b>\n\nОба игрока отвечают на одни и те же {size} вопросов, побеждает "
        "тот, у кого больше верных. Каждый решает в удобное время.\n{limit}",
    },
    "duel_limit": {"uz": "📊 Bu hafta: {left} ta duel qoldi", "ru": "📊 На этой неделе: осталось дуэлей {left}"},
    "duel_unlimited": {"uz": "📊 Duellar: cheksiz", "ru": "📊 Дуэли: без ограничений"},
    "duel_limit_over": {
        "uz": "Bu haftalik bepul duellar tugadi ({n} ta). Dushanba kuni yangilanadi.",
        "ru": "Бесплатные дуэли на этой неделе закончились ({n}). Обновятся в понедельник.",
    },
    "random": {"uz": "🎲 Tasodifiy raqib", "ru": "🎲 Случайный соперник"},
    "friend": {"uz": "👥 Do'st bilan", "ru": "👥 С другом"},
    "duel_matched": {
        "uz": "🎲 Raqib topildi! Savollar sizga tayyor.",
        "ru": "🎲 Соперник найден! Вопросы готовы.",
    },
    "duel_searching": {
        "uz": "🎲 Raqib izlanmoqda. Hozir savollarni yechib qo'ying — kimdir qo'shilib, tugatganda natija keladi.",
        "ru": "🎲 Ищем соперника. Решите вопросы сейчас — итог придёт, когда кто-то присоединится и закончит.",
    },
    "duel_code": {
        "uz": "👥 Duel kodi: <code>{code}</code>\n\nDo'stingizga yuboring: botda <code>/duel {code}</code> "
        "deb yozsin. Siz esa hozir savollarni yechishingiz mumkin.",
        "ru": "👥 Код дуэли: <code>{code}</code>\n\nОтправьте другу: пусть напишет боту "
        "<code>/duel {code}</code>. А вы можете решать вопросы прямо сейчас.",
    },
    "duel_joined": {
        "uz": "⚔️ Duelga qo'shildingiz! Omad.",
        "ru": "⚔️ Вы присоединились к дуэли! Удачи.",
    },
    "duel_bad_code": {
        "uz": "Bunday ochiq duel topilmadi. Kodni tekshiring.",
        "ru": "Открытая дуэль с таким кодом не найдена. Проверьте код.",
    },
    "duel_own": {"uz": "Bu sizning duelingiz — do'stingiz qo'shilishi kerak.", "ru": "Это ваша дуэль — должен присоединиться друг."},
    "opponent_joined": {
        "uz": "⚔️ Duelingizga raqib qo'shildi. U tugatgach natija keladi.",
        "ru": "⚔️ К вашей дуэли присоединился соперник. Итог придёт, когда он закончит.",
    },
    "empty": {
        "uz": "Hozircha testlar bazasi bo'sh. Savollar tez orada qo'shiladi.",
        "ru": "База тестов пока пуста. Вопросы скоро появятся.",
    },
    "mock_home": {
        "uz": "📝 <b>Mock imtihon</b>\n\nGacha {size} ta savol, har biriga {sec} soniya (umumiy taymer). "
        "Javoblar oxirida ko'rsatiladi: javoblar varag'i, izohlar va taxminiy ball.\n"
        "<i>Taxminiy ball Rasch modeliga taqlid qiladi va rasmiy natija emas.</i>\n{limit}\n\nFanni tanlang:",
        "ru": "📝 <b>Пробный экзамен</b>\n\nДо {size} вопросов, по {sec} секунд на каждый (общий таймер). "
        "Ответы покажем в конце: лист ответов, пояснения и примерный балл.\n"
        "<i>Примерный балл имитирует модель Раша и не является официальным результатом.</i>\n{limit}\n\nВыберите предмет:",
    },
    "mock_limit": {"uz": "📊 Bu hafta: {left} ta bepul mock qoldi", "ru": "📊 На этой неделе: бесплатных экзаменов осталось {left}"},
    "mock_unlimited": {"uz": "📊 Mock imtihonlar: cheksiz", "ru": "📊 Пробные экзамены: без ограничений"},
    "mock_limit_over": {
        "uz": "Bu haftalik bepul mock imtihon ishlatildi. Yana yechish uchun mock sotib oling "
        "({price}) yoki dushanbani kuting.",
        "ru": "Бесплатный пробный экзамен на этой неделе использован. Купите ещё один ({price}) "
        "или дождитесь понедельника.",
    },
    "mock_paid": {"uz": "💳 Sotib olingan mocklar: {n} ta", "ru": "💳 Купленных экзаменов: {n}"},
    "buy": {"uz": "💳 Mock sotib olish — {price}", "ru": "💳 Купить экзамен — {price}"},
    "buy_text": {
        "uz": "💳 <b>Mock imtihon to'lovi (Tranzaksiya #{tx})</b>\n\nSumma: <b>{price}</b>\n"
        "Karta raqami: <code>{card}</code>\nQabul qiluvchi: <b>{holder}</b>\n\n"
        "<i>To'lovdan keyin chek skrinshotini shu chatga yuboring. Admin tasdiqlagach, "
        "/mock orqali imtihonni boshlashingiz mumkin.</i>",
        "ru": "💳 <b>Оплата пробного экзамена (Транзакция #{tx})</b>\n\nСумма: <b>{price}</b>\n"
        "Номер карты: <code>{card}</code>\nПолучатель: <b>{holder}</b>\n\n"
        "<i>После оплаты отправьте скриншот чека в этот чат. Когда администратор подтвердит, "
        "начните экзамен через /mock.</i>",
    },
    "mixed": {"uz": "🔀 Aralash", "ru": "🔀 Вперемешку"},
    "mock_q": {"uz": "📝 <b>{n}/{total}</b> · ⏱ {time} qoldi", "ru": "📝 <b>{n}/{total}</b> · ⏱ осталось {time}"},
    "mock_taken": {"uz": "{n}-savol: javob <b>{opt}</b> qabul qilindi", "ru": "Вопрос {n}: ответ <b>{opt}</b> принят"},
    "finish": {"uz": "🏁 Yakunlash", "ru": "🏁 Завершить"},
    "timeout": {"uz": "⏱ Vaqt tugadi.", "ru": "⏱ Время вышло."},
    "stale": {"uz": "Bu savol eskirgan.", "ru": "Этот вопрос устарел."},
    "mock_result": {
        "uz": "🏁 <b>Mock imtihon yakunlandi</b>\n\nTo'g'ri: <b>{correct}/{total}</b>\n"
        "Taxminiy ball: <b>{score}/100</b> <i>(rasmiy emas)</i>\n\n<b>Javoblar varag'i:</b>\n{sheet}",
        "ru": "🏁 <b>Пробный экзамен завершён</b>\n\nВерно: <b>{correct}/{total}</b>\n"
        "Примерный балл: <b>{score}/100</b> <i>(неофициально)</i>\n\n<b>Лист ответов:</b>\n{sheet}",
    },
    "explanations": {"uz": "📖 Izohlar", "ru": "📖 Пояснения"},
    "blank": {"uz": "javobsiz", "ru": "без ответа"},
    "right": {"uz": "To'g'ri javob", "ru": "Верный ответ"},
}


def tr(key: str, lang: str, **kwargs: object) -> str:
    text = TEXTS[key]["ru" if lang == "ru" else "uz"]
    return text.format(**kwargs) if kwargs else text


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


def _unlimited(user: User) -> bool:
    return bool(UserService.is_lawyer(user) or user.is_subscribed)


# --- duel ----------------------------------------------------------------------


async def _duel_home(message: Message, session: AsyncSession, user: User) -> None:
    lang = _lang(user)
    left = arena.duels_left(await arena.duels_this_week(session, user.id), _unlimited(user))
    limit = tr("duel_unlimited", lang) if left is None else tr("duel_limit", lang, left=left)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=tr("random", lang), callback_data="duel:rand")],
            [InlineKeyboardButton(text=tr("friend", lang), callback_data="duel:friend")],
        ]
    )
    await message.answer(tr("duel_home", lang, size=arena.DUEL_SIZE, limit=limit), reply_markup=kb)


async def _duel_allowed(message: Message, session: AsyncSession, user: User) -> bool:
    used = await arena.duels_this_week(session, user.id)
    if arena.duels_left(used, _unlimited(user)) == 0:
        await message.answer(tr("duel_limit_over", _lang(user), n=arena.WEEKLY_FREE_DUELS))
        return False
    return True


async def _notify(message: Message, telegram_id: int, text: str) -> None:
    if message.bot is None:
        return
    try:
        await message.bot.send_message(telegram_id, text)
    except Exception as e:  # noqa: BLE001
        logger.info("Could not notify duel challenger: %s", e)


@router.message(Command("duel"))
async def handle_duel_command(
    message: Message, command: CommandObject, session: AsyncSession, user: User | None = None
) -> None:
    if not user:
        return
    if not command.args:
        await _duel_home(message, session, user)
        return
    lang = _lang(user)
    duel = await arena.get_duel_by_code(session, command.args)
    if duel is None or duel.status != DUEL_WAITING:
        await message.answer(tr("duel_bad_code", lang))
        return
    if duel.challenger_id == user.id:
        await message.answer(tr("duel_own", lang))
        return
    if not await _duel_allowed(message, session, user):
        return
    quiz = await arena.join_duel(session, duel, user.id)
    await message.answer(tr("duel_joined", lang))
    challenger = await session.get(User, duel.challenger_id)
    if challenger:
        await _notify(message, challenger.telegram_id, tr("opponent_joined", _lang(challenger)))
    await _send_current(message, session, quiz, lang)


@router.callback_query(F.data == "duel:home")
async def handle_duel_home(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    await callback.answer()
    if user and isinstance(callback.message, Message):
        await _duel_home(callback.message, session, user)


@router.callback_query(F.data.in_({"duel:rand", "duel:friend"}))
async def handle_duel_start(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    await callback.answer()
    if not user or not isinstance(callback.message, Message):
        return
    message, lang = callback.message, _lang(user)
    if not await _duel_allowed(message, session, user):
        return
    if callback.data == "duel:rand":
        waiting = await arena.find_random_duel(session, user.id)
        if waiting is not None:
            quiz = await arena.join_duel(session, waiting, user.id)
            await message.answer(tr("duel_matched", lang))
            challenger = await session.get(User, waiting.challenger_id)
            if challenger:
                await _notify(message, challenger.telegram_id, tr("opponent_joined", _lang(challenger)))
            await _send_current(message, session, quiz, lang)
            return
    created = await arena.create_duel(session, user.id, None, is_random=callback.data == "duel:rand")
    if created is None:
        await message.answer(tr("empty", lang))
        return
    duel, quiz = created
    if duel.is_random:
        await message.answer(tr("duel_searching", lang))
    else:
        await message.answer(tr("duel_code", lang, code=duel.code))
    await _send_current(message, session, quiz, lang)


# --- mock exam -------------------------------------------------------------------


def _price() -> str:
    return PaymentService.format_service_price(arena.MOCK_PRICE)


def _buy_button(lang: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=tr("buy", lang, price=_price()), callback_data="mock:buy")


@router.callback_query(F.data == "mock:buy")
async def handle_mock_buy(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    """Pending card payment; the receipt photo goes through the existing admin confirmation flow."""
    await callback.answer()
    if not user or not isinstance(callback.message, Message):
        return
    tx = await arena.buy_mock(session, user)
    org = await OrgSettingsService.get_settings(session)
    await callback.message.answer(
        tr(
            "buy_text",
            _lang(user),
            tx=tx.id,
            price=_price(),
            card=html.escape(OrgSettingsService.card_text(org, _lang(user))),
            holder=html.escape(str(org.card_holder or "")),
        )
    )


def _clock(seconds: int) -> str:
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


async def _mock_home(message: Message, session: AsyncSession, user: User) -> None:
    lang = _lang(user)
    subjects = await qs.subjects(session)
    if not subjects:
        await message.answer(tr("empty", lang))
        return
    left = arena.mocks_left(await arena.mocks_this_week(session, user.id), _unlimited(user))
    limit = tr("mock_unlimited", lang) if left is None else tr("mock_limit", lang, left=left)
    paid = 0 if left is None else await arena.paid_mocks_left(session, user.id)
    if paid:
        limit += "\n" + tr("mock_paid", lang, n=paid)
    rows = [
        [InlineKeyboardButton(text=f"📚 {name} ({count})", callback_data=f"mock:s:{idx}")]
        for idx, (name, count) in enumerate(subjects)
    ]
    rows.append([InlineKeyboardButton(text=tr("mixed", lang), callback_data="mock:s:all")])
    if left is not None:
        rows.append([_buy_button(lang)])
    await message.answer(
        tr("mock_home", lang, size=arena.MOCK_SIZE, sec=arena.SECONDS_PER_QUESTION, limit=limit),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.message(Command("mock"))
async def handle_mock_command(message: Message, session: AsyncSession, user: User | None = None) -> None:
    if user:
        await _mock_home(message, session, user)


@router.callback_query(F.data == "mock:home")
async def handle_mock_home(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    await callback.answer()
    if user and isinstance(callback.message, Message):
        await _mock_home(callback.message, session, user)


def mock_question_text(mock: QuizMock, question: QuizQuestion, lang: str) -> str:
    header = tr(
        "mock_q",
        lang,
        n=mock.current_index + 1,
        total=len(mock.ids),
        time=_clock(arena.seconds_left(mock)),
    )
    options = "\n".join(
        f"<b>{letter})</b> {html.escape(question.option_text(letter))}" for letter in QUIZ_OPTIONS
    )
    return f"{header}\n\n{html.escape(question.question)}\n\n{options}"


async def _send_mock_question(message: Message, session: AsyncSession, mock: QuizMock, lang: str) -> None:
    question = await arena.mock_question(session, mock)
    if question is None:
        await _send_mock_result(message, session, mock, lang)
        return
    idx = mock.current_index
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=letter, callback_data=f"mock:a:{mock.id}:{idx}:{letter}")
                for letter in QUIZ_OPTIONS
            ],
            [InlineKeyboardButton(text=tr("finish", lang), callback_data=f"mock:f:{mock.id}")],
        ]
    )
    await message.answer(mock_question_text(mock, question, lang), reply_markup=kb)


def answer_sheet(mock: QuizMock, questions: list[QuizQuestion]) -> str:
    cells = []
    for idx, question in enumerate(questions):
        chosen = mock.answers[idx] if idx < len(mock.answers) else "-"
        right = question.correct_option.upper()
        cells.append(f"{idx + 1}. {chosen if chosen != '-' else '—'} {'✅' if chosen == right else f'❌({right})'}")
    return "\n".join(" · ".join(cells[i : i + 3]) for i in range(0, len(cells), 3))


async def _send_mock_result(message: Message, session: AsyncSession, mock: QuizMock, lang: str) -> None:
    await arena.finish_mock(session, mock)
    questions = await arena.mock_questions(session, mock)
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=tr("explanations", lang), callback_data=f"mock:e:{mock.id}")]]
    )
    await message.answer(
        tr(
            "mock_result",
            lang,
            correct=mock.correct_count,
            total=len(questions),
            score=mock.score,
            sheet=answer_sheet(mock, questions),
        ),
        reply_markup=kb,
    )


@router.callback_query(F.data.regexp(r"^mock:s:(\d+|all)$"))
async def handle_mock_subject(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    await callback.answer()
    if not user or not callback.data or not isinstance(callback.message, Message):
        return
    lang = _lang(user)
    access = await arena.mock_access(session, user.id, _unlimited(user))
    if access is None:
        await callback.message.answer(
            tr("mock_limit_over", lang, price=_price()),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[[_buy_button(lang)]]),
        )
        return
    raw = callback.data.rsplit(":", 1)[1]
    subject: str | None = None
    if raw != "all":
        subjects = await qs.subjects(session)
        if int(raw) >= len(subjects):
            return
        subject = subjects[int(raw)][0]
    mock = await arena.create_mock(session, user.id, subject, is_paid=access == "paid")
    if mock is None:
        await callback.message.answer(tr("empty", lang))
        return
    await _send_mock_question(callback.message, session, mock, lang)


@router.callback_query(F.data.regexp(r"^mock:a:\d+:\d+:[ABCD]$"))
async def handle_mock_answer(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if not user or not callback.data or not isinstance(callback.message, Message):
        await callback.answer()
        return
    lang = _lang(user)
    _, _, raw_mock, raw_idx, option = callback.data.split(":")
    mock = await arena.get_mock(session, int(raw_mock), user.id)
    if mock is None or mock.current_index != int(raw_idx) or mock.status != "active":
        await callback.answer(tr("stale", lang))
        return
    await callback.answer()
    expired = arena.seconds_left(mock) == 0
    finished = await arena.record_mock_answer(session, mock, int(raw_idx), option)
    note = tr("timeout", lang) if expired else tr("mock_taken", lang, n=int(raw_idx) + 1, opt=option)
    try:
        await callback.message.edit_text(note)
    except Exception as e:  # noqa: BLE001
        logger.debug("Could not edit mock message: %s", e)
    if finished:
        await _send_mock_result(callback.message, session, mock, lang)
    else:
        await _send_mock_question(callback.message, session, mock, lang)


@router.callback_query(F.data.regexp(r"^mock:f:\d+$"))
async def handle_mock_finish(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    await callback.answer()
    if not user or not callback.data or not isinstance(callback.message, Message):
        return
    mock = await arena.get_mock(session, int(callback.data.rsplit(":", 1)[1]), user.id)
    if mock is None:
        return
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception as e:  # noqa: BLE001
        logger.debug("Could not trim mock buttons: %s", e)
    await _send_mock_result(callback.message, session, mock, _lang(user))


@router.callback_query(F.data.regexp(r"^mock:e:\d+$"))
async def handle_mock_explanations(
    callback: CallbackQuery, session: AsyncSession, user: User | None = None
) -> None:
    await callback.answer()
    if not user or not callback.data or not isinstance(callback.message, Message):
        return
    lang = _lang(user)
    mock = await arena.get_mock(session, int(callback.data.rsplit(":", 1)[1]), user.id)
    if mock is None or mock.status != "finished":
        return
    chunk = ""
    for idx, question in enumerate(await arena.mock_questions(session, mock)):
        chosen = mock.answers[idx] if idx < len(mock.answers) else "-"
        right = question.correct_option.upper()
        mark = "✅" if chosen == right else "❌"
        source = html.escape(question.source)
        if question.lex_url:
            source = f'<a href="{html.escape(question.lex_url, quote=True)}">{source}</a>'
        block = (
            f"{mark} <b>{idx + 1}.</b> {html.escape(question.question)}\n"
            f"{tr('right', lang)}: <b>{right})</b> {html.escape(question.option_text(right))}"
            f"{'' if chosen != '-' else ' · ' + tr('blank', lang)}\n"
            f"💡 {html.escape(question.explanation)}\n📖 {source}\n\n"
        )
        if len(chunk) + len(block) > 3800:
            await callback.message.answer(chunk, disable_web_page_preview=True)
            chunk = ""
        chunk += block
    if chunk:
        await callback.message.answer(chunk, disable_web_page_preview=True)

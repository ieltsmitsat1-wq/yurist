"""TZ F12.2–F12.3: legal tests in the bot — subjects, A–D questions, rating, nickname."""

import html
import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.keyboards import MENU_QUIZ
from app.bot.states import QuizStates
from app.db.models.quiz import QUIZ_OPTIONS, QuizQuestion, QuizSession
from app.db.models.user import User
from app.services import quiz_arena_service as arena
from app.services import quiz_service as qs
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

router = Router(name="quiz_router")
router.message.filter(F.chat.type == "private")

TEXTS: dict[str, dict[str, str]] = {
    "home": {
        "uz": "🎓 <b>Huquqiy testlar</b>\n\n🏅 Ball: <b>{total}</b> (bu hafta: {week})\n"
        "📶 Daraja: <b>{level}</b> · 🔥 Ketma-ket to'g'ri: {streak} (rekord {best})\n{limit}\n"
        "Fanni tanlang — {size} ta savol beriladi:",
        "ru": "🎓 <b>Правовые тесты</b>\n\n🏅 Баллы: <b>{total}</b> (за неделю: {week})\n"
        "📶 Уровень: <b>{level}</b> · 🔥 Подряд верно: {streak} (рекорд {best})\n{limit}\n"
        "Выберите предмет — будет {size} вопросов:",
    },
    "limit_left": {"uz": "📊 Haftalik limit: {left} ta javob qoldi", "ru": "📊 Лимит недели: осталось {left} ответов"},
    "limit_none": {"uz": "📊 Limit: cheksiz", "ru": "📊 Лимит: без ограничений"},
    "limit_over": {
        "uz": "Bu haftalik bepul limit tugadi ({n} ta javob). Dushanba kuni yangilanadi.",
        "ru": "Бесплатный лимит недели исчерпан ({n} ответов). Обновится в понедельник.",
    },
    "mixed": {"uz": "🔀 Aralash", "ru": "🔀 Вперемешку"},
    "rating": {"uz": "🏆 Reyting", "ru": "🏆 Рейтинг"},
    "nick": {"uz": "✏️ Taxallus", "ru": "✏️ Псевдоним"},
    "empty": {
        "uz": "Hozircha testlar bazasi bo'sh. Savollar tez orada qo'shiladi.",
        "ru": "База тестов пока пуста. Вопросы скоро появятся.",
    },
    "correct": {"uz": "✅ To'g'ri! +{points} ball", "ru": "✅ Верно! +{points} баллов"},
    "wrong": {"uz": "❌ Noto'g'ri. To'g'ri javob: <b>{opt}</b>", "ru": "❌ Неверно. Правильный ответ: <b>{opt}</b>"},
    "level_up": {"uz": "\n🎉 Yangi daraja: <b>{level}</b>!", "ru": "\n🎉 Новый уровень: <b>{level}</b>!"},
    "explain": {"uz": "💡 <b>Izoh:</b> {text}", "ru": "💡 <b>Пояснение:</b> {text}"},
    "source": {"uz": "📖 Manba: {src}", "ru": "📖 Источник: {src}"},
    "next": {"uz": "➡️ Keyingi", "ru": "➡️ Дальше"},
    "report": {"uz": "⚠️ Xato savol", "ru": "⚠️ Ошибка в вопросе"},
    "stop": {"uz": "⏹ To'xtatish", "ru": "⏹ Стоп"},
    "reported": {
        "uz": "Rahmat! Savol admin tekshiruviga yuborildi.",
        "ru": "Спасибо! Вопрос отправлен на проверку.",
    },
    "summary": {
        "uz": "🏁 <b>Test yakunlandi</b>\n\nTo'g'ri javoblar: <b>{correct}/{total}</b>\nOlingan ball: <b>+{points}</b>",
        "ru": "🏁 <b>Тест завершён</b>\n\nВерных ответов: <b>{correct}/{total}</b>\nНабрано баллов: <b>+{points}</b>",
    },
    "again": {"uz": "🔁 Yana test", "ru": "🔁 Ещё тест"},
    "stale": {"uz": "Bu savol eskirgan.", "ru": "Этот вопрос устарел."},
    "board": {
        "uz": "🏆 <b>Reyting</b>\n\n<b>Bu hafta:</b>\n{week}\n\n<b>Umumiy:</b>\n{total}",
        "ru": "🏆 <b>Рейтинг</b>\n\n<b>За неделю:</b>\n{week}\n\n<b>Общий:</b>\n{total}",
    },
    "board_empty": {"uz": "— hali hech kim yo'q", "ru": "— пока никого"},
    "ask_nick": {
        "uz": "Reytingda ko'rinadigan taxallusni yozing (2–20 belgi: harf, raqam, bo'shliq, _ . -):",
        "ru": "Напишите псевдоним для рейтинга (2–20 символов: буквы, цифры, пробел, _ . -):",
    },
    "nick_ok": {"uz": "✅ Taxallus saqlandi: <b>{nick}</b>", "ru": "✅ Псевдоним сохранён: <b>{nick}</b>"},
    "nick_invalid": {"uz": "Taxallus 2–20 belgidan iborat bo'lsin.", "ru": "Псевдоним должен быть 2–20 символов."},
    "nick_taken": {"uz": "Bu taxallus band. Boshqasini yozing.", "ru": "Этот псевдоним занят. Напишите другой."},
    "stats_btn": {"uz": "📈 Ko'rsatkichlar", "ru": "📈 Показатели"},
    "stats": {
        "uz": "📈 <b>Ko'rsatkichlar</b>\n\nBu hafta: <b>{answered}</b> ta javob · <b>{pct}%</b> to'g'ri\n"
        "O'tgan hafta: {last_answered} ta · {last_pct}% {trend}\n"
        "Mashq kunlari: <b>{days}/7</b>\nDuel: {duels} · Mock imtihon: {mocks}\n\n"
        "<b>14 kun</b> (o'tgan hafta │ bu hafta):\n<pre>{chart}</pre>",
        "ru": "📈 <b>Показатели</b>\n\nЭта неделя: <b>{answered}</b> ответов · <b>{pct}%</b> верно\n"
        "Прошлая неделя: {last_answered} · {last_pct}% {trend}\n"
        "Дней практики: <b>{days}/7</b>\nДуэли: {duels} · Пробные экзамены: {mocks}\n\n"
        "<b>14 дней</b> (прошлая │ эта неделя):\n<pre>{chart}</pre>",
    },
    "duel_btn": {"uz": "⚔️ Duel", "ru": "⚔️ Дуэль"},
    "mock_btn": {"uz": "📝 Mock imtihon", "ru": "📝 Пробный экзамен"},
    "duel_wait": {
        "uz": "⚔️ Duel natijasi raqibingiz yechib bo'lgach keladi.",
        "ru": "⚔️ Итог дуэли придёт, когда соперник закончит.",
    },
    "duel_win": {
        "uz": "🏆 <b>Duelda g'alaba!</b>\nSiz: {mine}/{total} · Raqib: {theirs}/{total}",
        "ru": "🏆 <b>Победа в дуэли!</b>\nВы: {mine}/{total} · Соперник: {theirs}/{total}",
    },
    "duel_lose": {
        "uz": "⚔️ <b>Duel yakunlandi — bu safar raqib kuchliroq.</b>\nSiz: {mine}/{total} · Raqib: {theirs}/{total}",
        "ru": "⚔️ <b>Дуэль окончена — в этот раз соперник сильнее.</b>\nВы: {mine}/{total} · Соперник: {theirs}/{total}",
    },
    "duel_draw": {
        "uz": "🤝 <b>Duel durang!</b>\nSiz: {mine}/{total} · Raqib: {theirs}/{total}",
        "ru": "🤝 <b>Ничья в дуэли!</b>\nВы: {mine}/{total} · Соперник: {theirs}/{total}",
    },
}


def tr(key: str, lang: str, **kwargs: object) -> str:
    text = TEXTS[key]["ru" if lang == "ru" else "uz"]
    return text.format(**kwargs) if kwargs else text


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


def _unlimited(user: User) -> bool:
    return bool(UserService.is_lawyer(user) or user.is_subscribed)


async def _home(message: Message, session: AsyncSession, user: User) -> None:
    lang = _lang(user)
    profile = await qs.get_profile(session, user.id)
    await session.commit()
    subjects = await qs.subjects(session)
    if not subjects:
        await message.answer(tr("empty", lang))
        return
    left = qs.weekly_left(profile, _unlimited(user))
    limit = tr("limit_none", lang) if left is None else tr("limit_left", lang, left=left)
    rows = [
        [InlineKeyboardButton(text=f"📚 {name} ({count})", callback_data=f"quiz:s:{idx}")]
        for idx, (name, count) in enumerate(subjects)
    ]
    rows.append([InlineKeyboardButton(text=tr("mixed", lang), callback_data="quiz:s:all")])
    rows.append(
        [
            InlineKeyboardButton(text=tr("duel_btn", lang), callback_data="duel:home"),
            InlineKeyboardButton(text=tr("mock_btn", lang), callback_data="mock:home"),
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(text=tr("rating", lang), callback_data="quiz:rating"),
            InlineKeyboardButton(text=tr("stats_btn", lang), callback_data="quiz:stats"),
            InlineKeyboardButton(text=tr("nick", lang), callback_data="quiz:nick"),
        ]
    )
    await message.answer(
        tr(
            "home",
            lang,
            total=profile.total_points,
            week=profile.week_points,
            level=qs.LEVEL_NAMES.get(profile.level, profile.level),
            streak=profile.streak,
            best=profile.best_streak,
            limit=limit,
            size=qs.SESSION_SIZE,
        ),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.message(Command("test"))
@router.message(F.text.in_(set(MENU_QUIZ.values())))
async def handle_quiz_home(message: Message, session: AsyncSession, user: User | None = None) -> None:
    if user:
        await _home(message, session, user)


def question_text(quiz: QuizSession, question: QuizQuestion) -> str:
    header = f"❓ <b>{quiz.current_index + 1}/{len(quiz.ids)}</b> · {html.escape(question.subject)}"
    options = "\n".join(
        f"<b>{letter})</b> {html.escape(question.option_text(letter))}" for letter in QUIZ_OPTIONS
    )
    return f"{header}\n\n{html.escape(question.question)}\n\n{options}"


def _answer_kb(quiz: QuizSession, question: QuizQuestion, lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=letter, callback_data=f"quiz:a:{quiz.id}:{question.id}:{letter}")
                for letter in QUIZ_OPTIONS
            ],
            [InlineKeyboardButton(text=tr("stop", lang), callback_data=f"quiz:stop:{quiz.id}")],
        ]
    )


async def _send_current(message: Message, session: AsyncSession, quiz: QuizSession, lang: str) -> None:
    question = await qs.current_question(session, quiz)
    if question is None:
        await _send_summary(message, quiz, lang)
        return
    await message.answer(question_text(quiz, question), reply_markup=_answer_kb(quiz, question, lang))


async def _send_summary(message: Message, quiz: QuizSession, lang: str) -> None:
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=tr("again", lang), callback_data="quiz:home")],
            [InlineKeyboardButton(text=tr("rating", lang), callback_data="quiz:rating")],
        ]
    )
    answered = min(quiz.current_index, len(quiz.ids))
    await message.answer(
        tr("summary", lang, correct=quiz.correct_count, total=answered, points=quiz.points),
        reply_markup=kb,
    )


@router.callback_query(F.data == "quiz:home")
async def handle_home_callback(
    callback: CallbackQuery, session: AsyncSession, user: User | None = None
) -> None:
    await callback.answer()
    if user and isinstance(callback.message, Message):
        await _home(callback.message, session, user)


@router.callback_query(F.data.startswith("quiz:s:"))
async def handle_subject(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    await callback.answer()
    if not user or not callback.data or not isinstance(callback.message, Message):
        return
    lang = _lang(user)
    profile = await qs.get_profile(session, user.id)
    if qs.weekly_left(profile, _unlimited(user)) == 0:
        await callback.message.answer(tr("limit_over", lang, n=qs.WEEKLY_FREE_ANSWERS))
        return
    raw = callback.data.split(":", 2)[2]
    subject: str | None = None
    if raw != "all":
        subjects = await qs.subjects(session)
        if not raw.isdigit() or int(raw) >= len(subjects):
            return
        subject = subjects[int(raw)][0]
    quiz = await qs.start_session(session, user.id, subject)
    if quiz is None:
        await callback.message.answer(tr("empty", lang))
        return
    await _send_current(callback.message, session, quiz, lang)


@router.callback_query(F.data.regexp(r"^quiz:a:\d+:\d+:[ABCD]$"))
async def handle_answer(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if not user or not callback.data or not isinstance(callback.message, Message):
        await callback.answer()
        return
    lang = _lang(user)
    _, _, raw_session, raw_question, option = callback.data.split(":")
    quiz = await qs.get_session(session, int(raw_session), user.id)
    question = await qs.current_question(session, quiz) if quiz else None
    if quiz is None or question is None or question.id != int(raw_question):
        await callback.answer(tr("stale", lang))
        return
    profile = await qs.get_profile(session, user.id)
    if qs.weekly_left(profile, _unlimited(user)) == 0:
        await callback.answer()
        await callback.message.answer(tr("limit_over", lang, n=qs.WEEKLY_FREE_ANSWERS))
        return

    result = await qs.answer(session, quiz, question, option)
    await callback.answer("✅" if result.is_correct else "❌")
    verdict = (
        tr("correct", lang, points=result.points)
        if result.is_correct
        else tr("wrong", lang, opt=result.correct_option)
    )
    if result.level_up:
        profile = await qs.get_profile(session, user.id)
        verdict += tr("level_up", lang, level=qs.LEVEL_NAMES.get(profile.level, profile.level))
    source = html.escape(question.source)
    if question.lex_url:
        source = f'<a href="{html.escape(question.lex_url, quote=True)}">{source}</a>'
    feedback = (
        f"{question_text_answered(question, option)}\n\n{verdict}\n\n"
        f"{tr('explain', lang, text=html.escape(question.explanation))}\n{tr('source', lang, src=source)}"
    )
    buttons = [[InlineKeyboardButton(text=tr("report", lang), callback_data=f"quiz:r:{question.id}")]]
    if not result.finished:
        buttons.insert(
            0,
            [
                InlineKeyboardButton(text=tr("next", lang), callback_data=f"quiz:n:{quiz.id}:{question.id}"),
                InlineKeyboardButton(text=tr("stop", lang), callback_data=f"quiz:stop:{quiz.id}"),
            ],
        )
    try:
        await callback.message.edit_text(
            feedback,
            reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
            disable_web_page_preview=True,
        )
    except Exception as e:  # noqa: BLE001
        logger.debug("Could not edit quiz message: %s", e)
        await callback.message.answer(feedback, reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons))
    if result.finished:
        await _send_summary(callback.message, quiz, lang)
        await after_session_end(callback.message, session, quiz, lang)


def question_text_answered(question: QuizQuestion, chosen: str) -> str:
    lines = []
    for letter in QUIZ_OPTIONS:
        mark = "✅" if letter == question.correct_option.upper() else ("❌" if letter == chosen else "▫️")
        lines.append(f"{mark} <b>{letter})</b> {html.escape(question.option_text(letter))}")
    return f"{html.escape(question.question)}\n\n" + "\n".join(lines)


@router.callback_query(F.data.regexp(r"^quiz:n:\d+:\d+$"))
async def handle_next(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    await callback.answer()
    if not user or not callback.data or not isinstance(callback.message, Message):
        return
    lang = _lang(user)
    _, _, raw_session, raw_question = callback.data.split(":")
    quiz = await qs.get_session(session, int(raw_session), user.id)
    if quiz is None:
        return
    # Keep only the report button on the answered question.
    report_kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=tr("report", lang), callback_data=f"quiz:r:{raw_question}")]]
    )
    try:
        await callback.message.edit_reply_markup(reply_markup=report_kb)
    except Exception as e:  # noqa: BLE001
        logger.debug("Could not trim quiz buttons: %s", e)
    await _send_current(callback.message, session, quiz, lang)


@router.callback_query(F.data.regexp(r"^quiz:stop:\d+$"))
async def handle_stop(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    await callback.answer()
    if not user or not callback.data or not isinstance(callback.message, Message):
        return
    quiz = await qs.get_session(session, int(callback.data.rsplit(":", 1)[1]), user.id)
    if quiz is None:
        return
    await qs.stop_session(session, quiz)
    await callback.message.edit_reply_markup(reply_markup=None)
    await _send_summary(callback.message, quiz, _lang(user))
    await after_session_end(callback.message, session, quiz, _lang(user))


async def after_session_end(message: Message, session: AsyncSession, quiz: QuizSession, lang: str) -> None:
    """If the session was a duel run, tell the player to wait or announce the result to both sides."""
    outcome = await arena.on_session_end(session, quiz)
    if outcome is None:
        return
    if not outcome.finished or outcome.opponent is None or outcome.opponent_correct is None:
        await message.answer(tr("duel_wait", lang))
        return
    total = len(outcome.duel.question_ids.split(","))
    sides = (
        (outcome.challenger, outcome.challenger_correct, outcome.opponent_correct),
        (outcome.opponent, outcome.opponent_correct, outcome.challenger_correct),
    )
    for player, mine, theirs in sides:
        winner = outcome.duel.winner_id
        key = "duel_draw" if winner is None else ("duel_win" if winner == player.id else "duel_lose")
        text = tr(key, _lang(player), mine=mine, theirs=theirs, total=total)
        if player.id == quiz.user_id:
            await message.answer(text)
        elif message.bot is not None:
            try:
                await message.bot.send_message(player.telegram_id, text)
            except Exception as e:  # noqa: BLE001
                logger.info("Could not send duel result to user %s: %s", player.id, e)


@router.callback_query(F.data.regexp(r"^quiz:r:\d+$"))
async def handle_report(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if not user or not callback.data:
        await callback.answer()
        return
    await qs.report_question(session, int(callback.data.rsplit(":", 1)[1]), user.id)
    await callback.answer(tr("reported", _lang(user)), show_alert=True)


async def _send_rating(message: Message, session: AsyncSession, lang: str) -> None:
    def fmt(rows: list[tuple[str, int]]) -> str:
        if not rows:
            return tr("board_empty", lang)
        medals = ["🥇", "🥈", "🥉"]
        return "\n".join(
            f"{medals[i] if i < 3 else f'{i + 1}.'} {html.escape(name)} — {points}"
            for i, (name, points) in enumerate(rows)
        )

    week = await qs.leaderboard(session, weekly=True)
    total = await qs.leaderboard(session, weekly=False)
    await message.answer(tr("board", lang, week=fmt(week), total=fmt(total)))


WEEKDAYS = {"uz": ("Du", "Se", "Ch", "Pa", "Ju", "Sh", "Ya"), "ru": ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")}
BAR_WIDTH = 6


def _bar(value: int, peak: int) -> str:
    filled = round(value * BAR_WIDTH / peak) if peak else 0
    if value and not filled:
        filled = 1
    return "█" * filled + "·" * (BAR_WIDTH - filled)


def stats_chart(compare: qs.WeekCompare, lang: str) -> str:
    peak = max(d.answered for d in compare.last_week + compare.this_week)
    lines = []
    for name, last, this in zip(WEEKDAYS[lang], compare.last_week, compare.this_week, strict=True):
        lines.append(f"{name} {_bar(last.answered, peak)} {last.answered:>3} │ {_bar(this.answered, peak)} {this.answered:>3}")
    return "\n".join(lines)


async def _send_stats(message: Message, session: AsyncSession, user: User) -> None:
    lang = _lang(user)
    compare = await qs.week_compare(session, user.id)
    answered, _ = compare.totals(compare.this_week)
    last_answered, _ = compare.totals(compare.last_week)
    pct, last_pct = compare.percent(compare.this_week), compare.percent(compare.last_week)
    diff = pct - last_pct
    if not answered or not last_answered:
        trend = ""
    elif diff > 0:
        trend = f"↑ +{diff}%"
    elif diff < 0:
        trend = f"↓ {diff}%"
    else:
        trend = "="
    await message.answer(
        tr(
            "stats",
            lang,
            answered=answered,
            pct=pct,
            last_answered=last_answered,
            last_pct=last_pct,
            trend=trend,
            days=compare.active_days(compare.this_week),
            duels=await arena.duels_this_week(session, user.id),
            mocks=await arena.mocks_started_this_week(session, user.id),
            chart=stats_chart(compare, lang),
        )
    )


@router.callback_query(F.data == "quiz:stats")
async def handle_stats(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    await callback.answer()
    if user and isinstance(callback.message, Message):
        await _send_stats(callback.message, session, user)


@router.message(Command("reyting"))
async def handle_rating_command(message: Message, session: AsyncSession, user: User | None = None) -> None:
    await _send_rating(message, session, _lang(user))


@router.callback_query(F.data == "quiz:rating")
async def handle_rating_callback(
    callback: CallbackQuery, session: AsyncSession, user: User | None = None
) -> None:
    await callback.answer()
    if isinstance(callback.message, Message):
        await _send_rating(callback.message, session, _lang(user))


async def _save_nickname(message: Message, session: AsyncSession, user: User, raw: str) -> bool:
    lang = _lang(user)
    error = await qs.set_nickname(session, user.id, raw)
    if error:
        await message.answer(tr(f"nick_{error}", lang))
        return False
    await message.answer(tr("nick_ok", lang, nick=html.escape(qs.validate_nickname(raw) or raw)))
    return True


@router.message(Command("taxallus"))
async def handle_nick_command(
    message: Message,
    command: CommandObject,
    state: FSMContext,
    session: AsyncSession,
    user: User | None = None,
) -> None:
    if not user:
        return
    if command.args:
        await _save_nickname(message, session, user, command.args)
        return
    await state.set_state(QuizStates.waiting_nickname)
    await message.answer(tr("ask_nick", _lang(user)))


@router.callback_query(F.data == "quiz:nick")
async def handle_nick_callback(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    await callback.answer()
    if isinstance(callback.message, Message):
        await state.set_state(QuizStates.waiting_nickname)
        await callback.message.answer(tr("ask_nick", _lang(user)))


@router.message(QuizStates.waiting_nickname, F.text)
async def handle_nick_text(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    if user and message.text and await _save_nickname(message, session, user, message.text):
        await state.clear()

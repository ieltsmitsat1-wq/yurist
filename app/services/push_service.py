"""Scheduled push content (F14): daily quiz question / "Did you know?" fact, opt-out settings.

Content is never generated here: quiz questions are authored by an admin (with source and
lex.uz link) and facts are taken verbatim from the Lex.uz knowledge base (``legal_chunks``).
"""

import asyncio
import html
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone

from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardMarkup
from sqlalchemy import exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.push_keyboards import QUIZ_OPTIONS, fact_kb, quiz_answer_kb
from app.db.models.legal_chunk import LegalChunk
from app.db.models.push import (
    PUSH_KIND_DAILY_QUIZ,
    PUSH_KIND_DID_YOU_KNOW,
    PUSH_KINDS,
    DailyQuestion,
    DailyQuizAnswer,
    PushDelivery,
    PushSetting,
)
from app.db.models.user import User

logger = logging.getLogger(__name__)

# Uzbekistan has no DST: a fixed offset avoids depending on the tzdata package.
TASHKENT_TZ = timezone(timedelta(hours=5))
FACT_MAX_CHARS = 600
SEND_INTERVAL_SECONDS = 0.05  # ~20 messages/s, under Telegram's ~30/s broadcast limit

SendFunc = Callable[[int, str, InlineKeyboardMarkup], Awaitable[object]]


@dataclass(frozen=True)
class LegalFact:
    """A verbatim excerpt of one law article."""

    law_title: str
    article_number: str
    text: str
    lex_url: str | None


def today_tashkent(now: datetime | None = None) -> date:
    """Current calendar date in Tashkent."""
    return (now or datetime.now(UTC)).astimezone(TASHKENT_TZ).date()


def kind_for_day(day: date) -> str:
    """Alternate pushes: quiz on even days, fact on odd days."""
    return PUSH_KIND_DAILY_QUIZ if day.toordinal() % 2 == 0 else PUSH_KIND_DID_YOU_KNOW


# ---------------------------------------------------------------- settings


async def get_push_setting(session: AsyncSession, user_id: int) -> PushSetting:
    """Return the user's push settings, creating the default (all on) row if missing."""
    res = await session.execute(select(PushSetting).where(PushSetting.user_id == user_id))
    setting = res.scalar_one_or_none()
    if setting is None:
        setting = PushSetting(user_id=user_id)
        session.add(setting)
        await session.flush()
    return setting


def setting_states(setting: PushSetting) -> dict[str, bool]:
    """Map of push kind to whether it is enabled."""
    return {kind: bool(getattr(setting, kind)) for kind in PUSH_KINDS}


async def set_push_enabled(session: AsyncSession, user_id: int, kind: str, enabled: bool) -> PushSetting:
    """Turn one push kind on or off for a user."""
    if kind not in PUSH_KINDS:
        raise ValueError(f"Unknown push kind: {kind}")
    setting = await get_push_setting(session, user_id)
    setattr(setting, kind, enabled)
    await session.commit()
    return setting


async def toggle_push(session: AsyncSession, user_id: int, kind: str) -> PushSetting:
    """Flip one push kind for a user."""
    setting = await get_push_setting(session, user_id)
    return await set_push_enabled(session, user_id, kind, not getattr(setting, kind))


async def mark_blocked(session: AsyncSession, user_id: int, blocked: bool = True) -> None:
    """Record that the user blocked (or came back to) the bot."""
    setting = await get_push_setting(session, user_id)
    if setting.is_blocked != blocked:
        setting.is_blocked = blocked
        await session.commit()


async def clear_blocked(session: AsyncSession, user_id: int) -> None:
    """The user is back (for example sent /start): scheduled messages may reach them again."""
    result = await session.execute(
        update(PushSetting)
        .where(PushSetting.user_id == user_id, PushSetting.is_blocked.is_(True))
        .values(is_blocked=False)
    )
    if getattr(result, "rowcount", 0):
        await session.commit()


# ---------------------------------------------------------------- content


async def pick_question(session: AsyncSession, day: date) -> DailyQuestion | None:
    """Deterministically rotate through active questions, one per day."""
    count = (
        await session.execute(select(func.count(DailyQuestion.id)).where(DailyQuestion.is_active.is_(True)))
    ).scalar() or 0
    if count == 0:
        return None
    res = await session.execute(
        select(DailyQuestion)
        .where(DailyQuestion.is_active.is_(True))
        .order_by(DailyQuestion.id)
        .offset(day.toordinal() % count)
        .limit(1)
    )
    return res.scalar_one_or_none()


async def pick_fact(session: AsyncSession, day: date) -> LegalFact | None:
    """Pick one knowledge-base article that has an article number, rotating daily."""
    condition = LegalChunk.article_number.is_not(None)
    count = (await session.execute(select(func.count(LegalChunk.id)).where(condition))).scalar() or 0
    if count == 0:
        return None
    row = (
        await session.execute(
            select(LegalChunk.law_title, LegalChunk.article_number, LegalChunk.chunk_text, LegalChunk.lex_url)
            .where(condition)
            .order_by(LegalChunk.id)
            .offset(day.toordinal() % count)
            .limit(1)
        )
    ).first()
    if row is None:
        return None
    return LegalFact(law_title=row[0], article_number=row[1] or "", text=row[2], lex_url=row[3])


def _truncate(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return f"{cut}…"


def format_question(question: DailyQuestion) -> str:
    """Telegram HTML text for a daily question."""
    esc = html.escape
    options = (question.option_a, question.option_b, question.option_c, question.option_d)
    lines = [f"🎯 <b>Kunlik savol · {esc(question.law_title)}</b>", "", esc(question.question), ""]
    lines += [f"<b>{letter})</b> {esc(text)}" for letter, text in zip(QUIZ_OPTIONS, options, strict=True)]
    return "\n".join(lines)


def format_fact(fact: LegalFact) -> str:
    """Telegram HTML text for a "Did you know?" fact (verbatim article excerpt)."""
    esc = html.escape
    parts = [
        f"💡 <b>Bilasizmi? · {esc(fact.law_title)}</b>",
        "",
        esc(_truncate(fact.text, FACT_MAX_CHARS)),
        "",
        f"Manba: {esc(fact.law_title)}, {esc(fact.article_number)}",
    ]
    if fact.lex_url:
        parts.append(f'🔗 <a href="{esc(fact.lex_url, quote=True)}">lex.uz</a>')
    return "\n".join(parts)


# ---------------------------------------------------------------- answers


@dataclass(frozen=True)
class AnswerResult:
    is_correct: bool
    already_answered: bool
    correct_option: str


async def record_answer(
    session: AsyncSession, user_id: int, question: DailyQuestion, chosen: str
) -> AnswerResult:
    """Store the user's first answer; later taps return the stored result."""
    chosen = chosen.upper()
    if chosen not in QUIZ_OPTIONS:
        raise ValueError(f"Invalid option: {chosen}")
    res = await session.execute(
        select(DailyQuizAnswer).where(
            DailyQuizAnswer.user_id == user_id, DailyQuizAnswer.question_id == question.id
        )
    )
    previous = res.scalar_one_or_none()
    if previous is not None:
        return AnswerResult(previous.is_correct, True, question.correct_option)
    is_correct = chosen == question.correct_option
    session.add(
        DailyQuizAnswer(user_id=user_id, question_id=question.id, chosen_option=chosen, is_correct=is_correct)
    )
    await session.commit()
    return AnswerResult(is_correct, False, question.correct_option)


def format_answer_feedback(question: DailyQuestion, result: AnswerResult) -> str:
    """Explanation shown after answering."""
    esc = html.escape
    head = "✅ To'g'ri!" if result.is_correct else f"❌ Noto'g'ri. To'g'ri javob: <b>{result.correct_option}</b>"
    if result.already_answered:
        head = f"Siz bu savolga javob bergansiz. To'g'ri javob: <b>{result.correct_option}</b>"
    parts = [head, "", f"💡 {esc(question.explanation)}", f"📖 {esc(question.source)}"]
    if question.lex_url:
        parts.append(f'🔗 <a href="{esc(question.lex_url, quote=True)}">lex.uz</a>')
    return "\n".join(parts)


async def quiz_stats(session: AsyncSession, question_id: int) -> tuple[int, int]:
    """(total answers, correct answers) for a question."""
    row = (
        await session.execute(
            select(
                func.count(DailyQuizAnswer.id),
                func.count(DailyQuizAnswer.id).filter(DailyQuizAnswer.is_correct.is_(True)),
            ).where(DailyQuizAnswer.question_id == question_id)
        )
    ).one()
    return int(row[0] or 0), int(row[1] or 0)


# ---------------------------------------------------------------- broadcast


async def due_recipients(session: AsyncSession, kind: str, day: date) -> Sequence[User]:
    """Telegram users who have this push enabled and have not received any push today."""
    opted_out = exists().where(
        PushSetting.user_id == User.id,
        (getattr(PushSetting, kind).is_(False)) | (PushSetting.is_blocked.is_(True)),
    )
    already_sent = exists().where(PushDelivery.user_id == User.id, PushDelivery.sent_on == day)
    res = await session.execute(
        select(User)
        .where(User.platform == "telegram", User.telegram_id > 0, ~opted_out, ~already_sent)
        .order_by(User.id)
    )
    return res.scalars().all()


async def run_daily_push(session: AsyncSession, send: SendFunc, now: datetime | None = None) -> int:
    """Send today's push to every eligible user. Safe to re-run: sent users are skipped."""
    day = today_tashkent(now)
    kind = kind_for_day(day)
    question = await pick_question(session, day) if kind == PUSH_KIND_DAILY_QUIZ else None
    fact: LegalFact | None = None
    if question is None:
        kind = PUSH_KIND_DID_YOU_KNOW
        fact = await pick_fact(session, day)
    if question is None and fact is None:
        logger.info("Daily push skipped: no quiz questions or knowledge-base articles")
        return 0

    sent = 0
    for user in await due_recipients(session, kind, day):
        if question is not None:
            text, kb, item_id = format_question(question), quiz_answer_kb(question.id, user.language), question.id
        else:
            assert fact is not None
            text, kb, item_id = format_fact(fact), fact_kb(user.language), 0
        if await _send_one(session, send, user, text, kb):
            session.add(PushDelivery(user_id=user.id, kind=kind, item_id=item_id, sent_on=day))
            await session.commit()
            sent += 1
        await asyncio.sleep(SEND_INTERVAL_SECONDS)
    logger.info("Daily push (%s) sent to %d users", kind, sent)
    return sent


async def _send_one(
    session: AsyncSession, send: SendFunc, user: User, text: str, kb: InlineKeyboardMarkup
) -> bool:
    try:
        await send(user.telegram_id, text, kb)
        return True
    except TelegramRetryAfter as exc:
        await asyncio.sleep(exc.retry_after)
        return await _send_one(session, send, user, text, kb)
    except TelegramForbiddenError:
        await mark_blocked(session, user.id)
    except Exception as exc:  # noqa: BLE001 - one failed recipient must not stop the broadcast
        logger.warning("Daily push to user %d failed: %s", user.id, exc)
    return False

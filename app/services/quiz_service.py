"""Test engine logic (TZ F12.2–F12.3): sessions, scoring, levels, weekly limits, rating."""

import random
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.quiz import (
    QUIZ_OPTIONS,
    SESSION_ACTIVE,
    SESSION_FINISHED,
    SESSION_STOPPED,
    QuizAnswer,
    QuizProfile,
    QuizQuestion,
    QuizQuestionReport,
    QuizSession,
)
from app.db.models.user import User

SESSION_SIZE = 10
WEEKLY_FREE_ANSWERS = 120
MAX_LEVEL = 3
LEVEL_UP_STREAK = 5
POINTS_PER_LEVEL = 10
LEVEL_NAMES = {1: "Oson", 2: "O'rta", 3: "Qiyin"}

TASHKENT_TZ = timezone(timedelta(hours=5))
_NICK_RE = re.compile(r"^[\w .-]{2,20}$", re.UNICODE)


@dataclass
class AnswerResult:
    is_correct: bool
    correct_option: str
    question: QuizQuestion
    points: int
    level_up: bool
    finished: bool


def week_start(now: datetime | None = None) -> date:
    local = (now or datetime.now(UTC)).astimezone(TASHKENT_TZ).date()
    return local - timedelta(days=local.weekday())


def validate_nickname(raw: str) -> str | None:
    nick = " ".join(raw.split())
    return nick if _NICK_RE.match(nick) else None


async def get_profile(session: AsyncSession, user_id: int) -> QuizProfile:
    profile = (
        await session.execute(select(QuizProfile).where(QuizProfile.user_id == user_id))
    ).scalar_one_or_none()
    if profile is None:
        profile = QuizProfile(user_id=user_id, week_start=week_start())
        session.add(profile)
        await session.flush()
    elif profile.week_start != week_start():
        profile.week_start = week_start()
        profile.week_points = 0
        profile.week_answers = 0
    return profile


def weekly_left(profile: QuizProfile, unlimited: bool) -> int | None:
    """Remaining answers this week; None = unlimited."""
    return None if unlimited else max(0, WEEKLY_FREE_ANSWERS - profile.week_answers)


async def subjects(session: AsyncSession) -> list[tuple[str, int]]:
    stmt = (
        select(QuizQuestion.subject, func.count(QuizQuestion.id))
        .where(QuizQuestion.is_active.is_(True))
        .group_by(QuizQuestion.subject)
        .order_by(QuizQuestion.subject)
    )
    return [(str(s), int(n)) for s, n in (await session.execute(stmt)).all()]


async def start_session(
    session: AsyncSession, user_id: int, subject: str | None, size: int = SESSION_SIZE
) -> QuizSession | None:
    """Pick questions at or below the user's level (topped up from harder ones)."""
    profile = await get_profile(session, user_id)
    stmt = select(QuizQuestion.id, QuizQuestion.difficulty).where(QuizQuestion.is_active.is_(True))
    if subject:
        stmt = stmt.where(QuizQuestion.subject == subject)
    rows = (await session.execute(stmt)).all()
    if not rows:
        return None
    easy = [int(i) for i, d in rows if d <= profile.level]
    hard = [int(i) for i, d in rows if d > profile.level]
    random.shuffle(easy)
    random.shuffle(hard)
    chosen = (easy + hard)[:size]
    quiz = QuizSession(
        user_id=user_id, subject=subject, question_ids=",".join(str(i) for i in chosen)
    )
    session.add(quiz)
    await session.commit()
    await session.refresh(quiz)
    return quiz


async def get_session(session: AsyncSession, session_id: int, user_id: int) -> QuizSession | None:
    return (
        await session.execute(
            select(QuizSession).where(QuizSession.id == session_id, QuizSession.user_id == user_id)
        )
    ).scalar_one_or_none()


async def current_question(session: AsyncSession, quiz: QuizSession) -> QuizQuestion | None:
    ids = quiz.ids
    if quiz.status != SESSION_ACTIVE or quiz.current_index >= len(ids):
        return None
    return await session.get(QuizQuestion, ids[quiz.current_index])


async def answer(
    session: AsyncSession, quiz: QuizSession, question: QuizQuestion, option: str
) -> AnswerResult:
    option = option.upper()
    if option not in QUIZ_OPTIONS:
        raise ValueError("Invalid option")
    profile = await get_profile(session, quiz.user_id)
    correct = option == question.correct_option.upper()
    points = POINTS_PER_LEVEL * max(1, question.difficulty) if correct else 0
    level_up = False

    session.add(
        QuizAnswer(
            session_id=quiz.id,
            user_id=quiz.user_id,
            question_id=question.id,
            chosen_option=option,
            is_correct=correct,
        )
    )
    question.times_answered += 1
    profile.week_answers += 1
    if correct:
        question.times_correct += 1
        quiz.correct_count += 1
        quiz.points += points
        profile.total_points += points
        profile.week_points += points
        profile.streak += 1
        profile.best_streak = max(profile.best_streak, profile.streak)
        if profile.streak % LEVEL_UP_STREAK == 0 and profile.level < MAX_LEVEL:
            profile.level += 1
            level_up = True
    else:
        profile.streak = 0

    quiz.current_index += 1
    finished = quiz.current_index >= len(quiz.ids)
    if finished:
        quiz.status = SESSION_FINISHED
        quiz.finished_at = datetime.now(UTC)
    await session.commit()
    return AnswerResult(correct, question.correct_option.upper(), question, points, level_up, finished)


async def stop_session(session: AsyncSession, quiz: QuizSession) -> None:
    if quiz.status == SESSION_ACTIVE:
        quiz.status = SESSION_STOPPED
        quiz.finished_at = datetime.now(UTC)
        await session.commit()


async def set_nickname(session: AsyncSession, user_id: int, raw: str) -> str | None:
    """Returns an error key ("invalid"/"taken") or None on success."""
    nick = validate_nickname(raw)
    if not nick:
        return "invalid"
    taken = (
        await session.execute(
            select(QuizProfile.id).where(
                func.lower(QuizProfile.nickname) == nick.lower(), QuizProfile.user_id != user_id
            )
        )
    ).first()
    if taken:
        return "taken"
    profile = await get_profile(session, user_id)
    profile.nickname = nick
    await session.commit()
    return None


async def leaderboard(
    session: AsyncSession, weekly: bool, limit: int = 10
) -> list[tuple[str, int]]:
    column = QuizProfile.week_points if weekly else QuizProfile.total_points
    stmt = (
        select(QuizProfile.nickname, User.full_name, column)
        .join(User, User.id == QuizProfile.user_id)
        .where(column > 0)
        .order_by(column.desc(), QuizProfile.id)
        .limit(limit)
    )
    if weekly:
        stmt = stmt.where(QuizProfile.week_start == week_start())
    rows = (await session.execute(stmt)).all()
    return [(nick or _short_name(name), int(points)) for nick, name, points in rows]


def _short_name(full_name: str | None) -> str:
    """Hide surnames on the public board when no nickname is set."""
    first = (full_name or "").split(" ")[0].strip()
    return f"{first[:12]}***" if first else "Ishtirokchi"


@dataclass
class DayStat:
    day: date
    answered: int = 0
    correct: int = 0


@dataclass
class WeekCompare:
    """F12.4: last week vs this week, Monday-based, Tashkent days."""

    last_week: list[DayStat]
    this_week: list[DayStat]

    @staticmethod
    def totals(days: list[DayStat]) -> tuple[int, int]:
        return sum(d.answered for d in days), sum(d.correct for d in days)

    @staticmethod
    def percent(days: list[DayStat]) -> int:
        answered, correct = WeekCompare.totals(days)
        return round(correct * 100 / answered) if answered else 0

    @staticmethod
    def active_days(days: list[DayStat]) -> int:
        return sum(1 for d in days if d.answered)


async def week_compare(session: AsyncSession, user_id: int, now: datetime | None = None) -> WeekCompare:
    this_start = week_start(now)
    last_start = this_start - timedelta(days=7)
    days = {last_start + timedelta(days=i): DayStat(last_start + timedelta(days=i)) for i in range(14)}
    rows = (
        await session.execute(
            select(QuizAnswer.created_at, QuizAnswer.is_correct)
            .where(QuizAnswer.user_id == user_id)
            .order_by(QuizAnswer.id.desc())
            .limit(5000)
        )
    ).all()
    for created, is_correct in rows:
        stamp = created if created.tzinfo else created.replace(tzinfo=UTC)
        stat = days.get(stamp.astimezone(TASHKENT_TZ).date())
        if stat is not None:
            stat.answered += 1
            stat.correct += int(bool(is_correct))
    ordered = [days[k] for k in sorted(days)]
    return WeekCompare(last_week=ordered[:7], this_week=ordered[7:])


async def report_question(
    session: AsyncSession, question_id: int, user_id: int, comment: str | None = None
) -> QuizQuestionReport:
    report = QuizQuestionReport(question_id=question_id, user_id=user_id, comment=comment)
    session.add(report)
    await session.commit()
    return report


async def list_questions(
    session: AsyncSession, subject: str | None = None, active: bool | None = None
) -> Sequence[QuizQuestion]:
    stmt = select(QuizQuestion).order_by(QuizQuestion.id.desc())
    if subject:
        stmt = stmt.where(QuizQuestion.subject == subject)
    if active is not None:
        stmt = stmt.where(QuizQuestion.is_active.is_(active))
    return (await session.execute(stmt)).scalars().all()

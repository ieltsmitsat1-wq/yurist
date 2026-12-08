"""Duels (F12.3) and timed mock exams (F12.6) on top of the admin-authored question bank."""

import math
import random
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.quiz import (
    DUEL_ACTIVE,
    DUEL_FINISHED,
    DUEL_WAITING,
    MOCK_ACTIVE,
    MOCK_FINISHED,
    QUIZ_OPTIONS,
    SESSION_ACTIVE,
    QuizDuel,
    QuizMock,
    QuizQuestion,
    QuizSession,
)
from app.db.models.transaction import Transaction
from app.db.models.user import User
from app.services.payment_service import PaymentService
from app.services.quiz_service import TASHKENT_TZ, week_start

DUEL_SIZE = 5
WEEKLY_FREE_DUELS = 2
RANDOM_WAIT = timedelta(hours=24)

MOCK_SIZE = 30
SECONDS_PER_QUESTION = 60
WEEKLY_FREE_MOCKS = 1
MOCK_PRICE = 10_000  # so'm, TZ F12.6
MOCK_TX_REF = "📝 Mock imtihon"
PAID_STATUSES = ("completed", "fulfilled")
# Rasch item difficulty (logits) per admin difficulty level; a rough imitation, not the official scale.
DIFFICULTY_LOGITS = {1: -1.0, 2: 0.0, 3: 1.0}
THETA_BOUND = 3.0


def aware(dt: datetime) -> datetime:
    """SQLite returns naive datetimes; treat them as UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _week_start_dt(now: datetime | None = None) -> datetime:
    return datetime.combine(week_start(now), time.min, tzinfo=TASHKENT_TZ)


async def _pick_ids(session: AsyncSession, subject: str | None, size: int) -> list[int]:
    stmt = select(QuizQuestion.id).where(QuizQuestion.is_active.is_(True))
    if subject:
        stmt = stmt.where(QuizQuestion.subject == subject)
    ids = [int(i) for i in (await session.execute(stmt)).scalars().all()]
    random.shuffle(ids)
    return ids[:size]


def _csv(ids: Sequence[int]) -> str:
    return ",".join(str(i) for i in ids)


# --- duels -------------------------------------------------------------------


@dataclass
class DuelOutcome:
    duel: QuizDuel
    finished: bool  # both players done
    challenger: User
    opponent: User | None
    challenger_correct: int
    opponent_correct: int | None


async def duels_this_week(session: AsyncSession, user_id: int, now: datetime | None = None) -> int:
    since = _week_start_dt(now)
    rows = (
        await session.execute(
            select(QuizDuel)
            .where(or_(QuizDuel.challenger_id == user_id, QuizDuel.opponent_id == user_id))
            .order_by(QuizDuel.id.desc())
            .limit(50)
        )
    ).scalars().all()
    count = 0
    for duel in rows:
        started = duel.created_at if duel.challenger_id == user_id else duel.joined_at
        if started and aware(started) >= since:
            count += 1
    return count


def duels_left(used: int, unlimited: bool) -> int | None:
    return None if unlimited else max(0, WEEKLY_FREE_DUELS - used)


async def _new_session(session: AsyncSession, user_id: int, subject: str | None, ids: str) -> QuizSession:
    quiz = QuizSession(user_id=user_id, subject=subject, question_ids=ids)
    session.add(quiz)
    await session.flush()
    return quiz


async def create_duel(
    session: AsyncSession, user_id: int, subject: str | None, is_random: bool
) -> tuple[QuizDuel, QuizSession] | None:
    ids = await _pick_ids(session, subject, DUEL_SIZE)
    if not ids:
        return None
    quiz = await _new_session(session, user_id, subject, _csv(ids))
    duel = QuizDuel(
        code=secrets.token_hex(3).upper(),
        challenger_id=user_id,
        is_random=is_random,
        subject=subject,
        question_ids=quiz.question_ids,
        challenger_session_id=quiz.id,
    )
    session.add(duel)
    await session.commit()
    return duel, quiz


async def find_random_duel(
    session: AsyncSession, user_id: int, now: datetime | None = None
) -> QuizDuel | None:
    """Oldest open random duel from someone else, created within RANDOM_WAIT."""
    since = (now or datetime.now(UTC)) - RANDOM_WAIT
    rows = (
        await session.execute(
            select(QuizDuel)
            .where(
                QuizDuel.status == DUEL_WAITING,
                QuizDuel.is_random.is_(True),
                QuizDuel.challenger_id != user_id,
            )
            .order_by(QuizDuel.id)
            .limit(20)
        )
    ).scalars().all()
    return next((d for d in rows if aware(d.created_at) >= since), None)


async def get_duel_by_code(session: AsyncSession, code: str) -> QuizDuel | None:
    return (
        await session.execute(select(QuizDuel).where(QuizDuel.code == code.strip().upper()))
    ).scalar_one_or_none()


async def join_duel(session: AsyncSession, duel: QuizDuel, user_id: int) -> QuizSession:
    if duel.status != DUEL_WAITING or duel.challenger_id == user_id:
        raise ValueError("Duel is not joinable")
    quiz = await _new_session(session, user_id, duel.subject, duel.question_ids)
    duel.opponent_id = user_id
    duel.opponent_session_id = quiz.id
    duel.joined_at = datetime.now(UTC)
    duel.status = DUEL_ACTIVE
    await session.commit()
    return quiz


async def on_session_end(session: AsyncSession, quiz: QuizSession) -> DuelOutcome | None:
    """Call when a QuizSession finishes or stops; settles the duel once both players are done."""
    duel = (
        await session.execute(
            select(QuizDuel).where(
                or_(
                    QuizDuel.challenger_session_id == quiz.id,
                    QuizDuel.opponent_session_id == quiz.id,
                )
            )
        )
    ).scalar_one_or_none()
    if duel is None:
        return None
    mine = await session.get(QuizSession, duel.challenger_session_id)
    theirs = (
        await session.get(QuizSession, duel.opponent_session_id) if duel.opponent_session_id else None
    )
    challenger = await session.get(User, duel.challenger_id)
    opponent = await session.get(User, duel.opponent_id) if duel.opponent_id else None
    if mine is None or challenger is None:
        return None
    done = theirs is not None and SESSION_ACTIVE not in (mine.status, theirs.status)
    if done and theirs is not None and duel.status != DUEL_FINISHED:
        duel.status = DUEL_FINISHED
        duel.finished_at = datetime.now(UTC)
        if mine.correct_count != theirs.correct_count:
            duel.winner_id = (
                duel.challenger_id if mine.correct_count > theirs.correct_count else duel.opponent_id
            )
        await session.commit()
    return DuelOutcome(
        duel=duel,
        finished=done,
        challenger=challenger,
        opponent=opponent,
        challenger_correct=mine.correct_count,
        opponent_correct=theirs.correct_count if theirs else None,
    )


# --- mock exams --------------------------------------------------------------


async def mocks_this_week(session: AsyncSession, user_id: int, now: datetime | None = None) -> int:
    """Free (not paid-credit) mocks started this week."""
    since = _week_start_dt(now)
    rows = (
        await session.execute(
            select(QuizMock.created_at)
            .where(QuizMock.user_id == user_id, QuizMock.is_paid.is_(False))
            .order_by(QuizMock.id.desc())
            .limit(20)
        )
    ).scalars().all()
    return sum(1 for created in rows if aware(created) >= since)


async def mocks_started_this_week(session: AsyncSession, user_id: int, now: datetime | None = None) -> int:
    """All mocks (free and paid) started this week, for the stats screen."""
    since = _week_start_dt(now)
    rows = (
        await session.execute(
            select(QuizMock.created_at).where(QuizMock.user_id == user_id).order_by(QuizMock.id.desc()).limit(50)
        )
    ).scalars().all()
    return sum(1 for created in rows if aware(created) >= since)


def mocks_left(used: int, unlimited: bool) -> int | None:
    return None if unlimited else max(0, WEEKLY_FREE_MOCKS - used)


async def paid_mocks_left(session: AsyncSession, user_id: int) -> int:
    """Confirmed mock purchases minus mocks already started on a paid credit."""
    bought = (
        await session.execute(
            select(func.count(Transaction.id)).where(
                Transaction.user_id == user_id,
                Transaction.transaction_ref == MOCK_TX_REF,
                Transaction.payment_status.in_(PAID_STATUSES),
            )
        )
    ).scalar_one()
    used = (
        await session.execute(
            select(func.count(QuizMock.id)).where(QuizMock.user_id == user_id, QuizMock.is_paid.is_(True))
        )
    ).scalar_one()
    return max(0, int(bought) - int(used))


async def mock_access(session: AsyncSession, user_id: int, unlimited: bool) -> str | None:
    """'free', 'paid' (consumes a purchased credit) or None when the user must buy one."""
    if unlimited or mocks_left(await mocks_this_week(session, user_id), False):
        return "free"
    if await paid_mocks_left(session, user_id) > 0:
        return "paid"
    return None


async def buy_mock(session: AsyncSession, user: User) -> Transaction:
    """Record a pending card payment; it is confirmed by the admin through the usual receipt flow."""
    return await PaymentService.create_transaction(
        session=session,
        user=user,
        amount=MOCK_PRICE,
        payment_method="p2p_card",
        transaction_ref=MOCK_TX_REF,
    )


async def create_mock(
    session: AsyncSession,
    user_id: int,
    subject: str | None,
    now: datetime | None = None,
    is_paid: bool = False,
) -> QuizMock | None:
    ids = await _pick_ids(session, subject, MOCK_SIZE)
    if not ids:
        return None
    mock = QuizMock(
        user_id=user_id,
        subject=subject,
        question_ids=_csv(ids),
        answers="-" * len(ids),
        is_paid=is_paid,
        deadline=(now or datetime.now(UTC)) + timedelta(seconds=SECONDS_PER_QUESTION * len(ids)),
    )
    session.add(mock)
    await session.commit()
    await session.refresh(mock)
    return mock


async def get_mock(session: AsyncSession, mock_id: int, user_id: int) -> QuizMock | None:
    return (
        await session.execute(select(QuizMock).where(QuizMock.id == mock_id, QuizMock.user_id == user_id))
    ).scalar_one_or_none()


def seconds_left(mock: QuizMock, now: datetime | None = None) -> int:
    return max(0, int((aware(mock.deadline) - (now or datetime.now(UTC))).total_seconds()))


async def mock_question(session: AsyncSession, mock: QuizMock) -> QuizQuestion | None:
    ids = mock.ids
    if mock.status != MOCK_ACTIVE or mock.current_index >= len(ids):
        return None
    return await session.get(QuizQuestion, ids[mock.current_index])


async def record_mock_answer(
    session: AsyncSession, mock: QuizMock, index: int, option: str, now: datetime | None = None
) -> bool:
    """Store the answer for question `index`. Returns True when the mock is now finished."""
    option = option.upper()
    if option not in QUIZ_OPTIONS:
        raise ValueError("Invalid option")
    if mock.status != MOCK_ACTIVE or index != mock.current_index:
        raise ValueError("Stale answer")
    if seconds_left(mock, now) == 0:
        await finish_mock(session, mock)
        return True
    mock.answers = mock.answers[:index] + option + mock.answers[index + 1 :]
    mock.current_index += 1
    if mock.current_index >= len(mock.ids):
        await finish_mock(session, mock)
        return True
    await session.commit()
    return False


def estimate_theta(responses: Sequence[tuple[int, bool]]) -> float:
    """Rasch-model ability (MLE by bisection), clamped to ±THETA_BOUND for all-right/all-wrong."""
    if not responses:
        return -THETA_BOUND

    def gradient(theta: float) -> float:
        return sum(
            (1.0 if ok else 0.0) - 1 / (1 + math.exp(-(theta - DIFFICULTY_LOGITS.get(d, 0.0))))
            for d, ok in responses
        )

    low, high = -THETA_BOUND, THETA_BOUND
    if gradient(low) <= 0:
        return low
    if gradient(high) >= 0:
        return high
    for _ in range(60):
        mid = (low + high) / 2
        if gradient(mid) > 0:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def scaled_score(theta: float) -> int:
    """Map ability to an approximate 0–100 scale."""
    return round((theta + THETA_BOUND) / (2 * THETA_BOUND) * 100)


async def mock_questions(session: AsyncSession, mock: QuizMock) -> list[QuizQuestion]:
    ids = mock.ids
    found = {
        q.id: q
        for q in (await session.execute(select(QuizQuestion).where(QuizQuestion.id.in_(ids)))).scalars()
    }
    return [found[i] for i in ids if i in found]


async def finish_mock(session: AsyncSession, mock: QuizMock) -> None:
    if mock.status == MOCK_FINISHED:
        return
    questions = await mock_questions(session, mock)
    responses: list[tuple[int, bool]] = []
    for idx, question in enumerate(questions):
        chosen = mock.answers[idx] if idx < len(mock.answers) else "-"
        responses.append((question.difficulty, chosen == question.correct_option.upper()))
    mock.correct_count = sum(ok for _, ok in responses)
    mock.score = scaled_score(estimate_theta(responses))
    mock.status = MOCK_FINISHED
    mock.finished_at = datetime.now(UTC)
    await session.commit()

"""Duels and mock exams (TZ F12.3, F12.6). Question texts are placeholders, not legal content."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models.quiz import DUEL_ACTIVE, DUEL_FINISHED, MOCK_FINISHED, QuizQuestion
from app.db.models.user import User
from app.services import quiz_arena_service as arena
from app.services import quiz_service as qs


@pytest_asyncio.fixture
async def db() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


async def _user(db: AsyncSession, tg: int) -> User:
    user = User(telegram_id=tg, full_name=f"User {tg}")
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def _seed(db: AsyncSession, count: int, difficulty: int = 2) -> None:
    db.add_all(
        [
            QuizQuestion(
                subject="Fan A", question=f"Savol {i}", option_a="a", option_b="b", option_c="c",
                option_d="d", correct_option="B", explanation="izoh", source="Test manba",
                difficulty=difficulty,
            )
            for i in range(count)
        ]
    )
    await db.commit()


async def _play(db: AsyncSession, quiz_id: int, user_id: int, right: int) -> None:
    quiz = await qs.get_session(db, quiz_id, user_id)
    assert quiz is not None
    n = 0
    while (question := await qs.current_question(db, quiz)) is not None:
        await qs.answer(db, quiz, question, "B" if n < right else "A")
        n += 1


# --- rasch -------------------------------------------------------------------------


def test_theta_bounds_and_monotonic() -> None:
    assert arena.estimate_theta([]) == -arena.THETA_BOUND
    assert arena.estimate_theta([(2, True)] * 5) == arena.THETA_BOUND
    assert arena.estimate_theta([(2, False)] * 5) == -arena.THETA_BOUND
    half = arena.estimate_theta([(2, True), (2, False)])
    assert abs(half) < 1e-6  # half right on difficulty-0 items → theta 0
    more = arena.estimate_theta([(2, True), (2, True), (2, False)])
    assert more > half
    assert arena.scaled_score(-arena.THETA_BOUND) == 0
    assert arena.scaled_score(0.0) == 50
    assert arena.scaled_score(arena.THETA_BOUND) == 100


# --- duel ----------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_random_duel_match_and_result(db: AsyncSession) -> None:
    ali, vali = await _user(db, 1), await _user(db, 2)
    await _seed(db, 8)
    assert await arena.find_random_duel(db, ali.id) is None
    created = await arena.create_duel(db, ali.id, None, is_random=True)
    assert created is not None
    duel, ali_quiz = created
    assert len(duel.question_ids.split(",")) == arena.DUEL_SIZE
    assert await arena.find_random_duel(db, ali.id) is None  # not matched with yourself

    await _play(db, ali_quiz.id, ali.id, right=4)
    waiting = await arena.on_session_end(db, ali_quiz)
    assert waiting is not None and not waiting.finished

    found = await arena.find_random_duel(db, vali.id)
    assert found is not None and found.id == duel.id
    vali_quiz = await arena.join_duel(db, found, vali.id)
    assert duel.status == DUEL_ACTIVE and vali_quiz.question_ids == ali_quiz.question_ids
    await _play(db, vali_quiz.id, vali.id, right=2)
    outcome = await arena.on_session_end(db, vali_quiz)
    assert outcome is not None and outcome.finished
    assert duel.status == DUEL_FINISHED and duel.winner_id == ali.id
    assert (outcome.challenger_correct, outcome.opponent_correct) == (4, 2)


@pytest.mark.asyncio
async def test_friend_duel_code_draw_and_join_rules(db: AsyncSession) -> None:
    ali, vali, sami = await _user(db, 1), await _user(db, 2), await _user(db, 3)
    await _seed(db, 5)
    created = await arena.create_duel(db, ali.id, "Fan A", is_random=False)
    assert created is not None
    duel, ali_quiz = created
    assert await arena.find_random_duel(db, vali.id) is None  # friend duels never random-matched
    assert (await arena.get_duel_by_code(db, duel.code.lower())) is duel
    with pytest.raises(ValueError):
        await arena.join_duel(db, duel, ali.id)
    vali_quiz = await arena.join_duel(db, duel, vali.id)
    with pytest.raises(ValueError):
        await arena.join_duel(db, duel, sami.id)
    await _play(db, vali_quiz.id, vali.id, right=3)
    await _play(db, ali_quiz.id, ali.id, right=3)
    outcome = await arena.on_session_end(db, ali_quiz)
    assert outcome is not None and outcome.finished and duel.winner_id is None


@pytest.mark.asyncio
async def test_random_duel_expires_and_weekly_count(db: AsyncSession) -> None:
    ali, vali = await _user(db, 1), await _user(db, 2)
    await _seed(db, 5)
    created = await arena.create_duel(db, ali.id, None, is_random=True)
    assert created is not None
    later = datetime.now(UTC) + arena.RANDOM_WAIT + timedelta(minutes=1)
    assert await arena.find_random_duel(db, vali.id, now=later) is None
    assert await arena.duels_this_week(db, ali.id) == 1
    assert arena.duels_left(1, unlimited=False) == 1
    assert arena.duels_left(5, unlimited=False) == 0
    assert arena.duels_left(5, unlimited=True) is None


# --- mock ------------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mock_flow_sheet_and_score(db: AsyncSession) -> None:
    user = await _user(db, 1)
    await _seed(db, 4)
    mock = await arena.create_mock(db, user.id, None)
    assert mock is not None and len(mock.ids) == 4 and mock.answers == "----"
    assert arena.seconds_left(mock) > 3 * arena.SECONDS_PER_QUESTION
    with pytest.raises(ValueError):
        await arena.record_mock_answer(db, mock, 1, "B")  # out of order
    assert await arena.record_mock_answer(db, mock, 0, "B") is False
    assert await arena.record_mock_answer(db, mock, 1, "b") is False
    assert await arena.record_mock_answer(db, mock, 2, "A") is False
    assert await arena.record_mock_answer(db, mock, 3, "B") is True
    assert mock.status == MOCK_FINISHED and mock.answers == "BBAB" and mock.correct_count == 3
    assert mock.score == arena.scaled_score(arena.estimate_theta([(2, True)] * 3 + [(2, False)]))
    assert await arena.mocks_this_week(db, user.id) == 1


@pytest.mark.asyncio
async def test_mock_timeout_counts_blanks(db: AsyncSession) -> None:
    user = await _user(db, 1)
    await _seed(db, 3)
    mock = await arena.create_mock(db, user.id, None)
    assert mock is not None
    await arena.record_mock_answer(db, mock, 0, "B")
    late = datetime.now(UTC) + timedelta(hours=2)
    assert await arena.record_mock_answer(db, mock, 1, "B", now=late) is True
    assert mock.answers == "B--" and mock.correct_count == 1 and mock.status == MOCK_FINISHED


@pytest.mark.asyncio
async def test_paid_mock_credits(db: AsyncSession) -> None:
    from app.services.payment_service import PaymentService

    user = await _user(db, 1)
    await _seed(db, 2)
    assert await arena.mock_access(db, user.id, unlimited=False) == "free"
    assert await arena.create_mock(db, user.id, None) is not None
    assert await arena.mock_access(db, user.id, unlimited=False) is None
    assert await arena.mock_access(db, user.id, unlimited=True) == "free"

    tx = await arena.buy_mock(db, user)
    assert tx.payment_status == "pending" and tx.transaction_ref == arena.MOCK_TX_REF
    assert int(tx.amount) == arena.MOCK_PRICE
    assert await arena.paid_mocks_left(db, user.id) == 0  # not confirmed yet

    await PaymentService.confirm_payment(db, tx.id)
    assert await arena.paid_mocks_left(db, user.id) == 1
    assert await arena.mock_access(db, user.id, unlimited=False) == "paid"
    assert await arena.create_mock(db, user.id, None, is_paid=True) is not None
    assert await arena.paid_mocks_left(db, user.id) == 0
    assert await arena.mocks_this_week(db, user.id) == 1  # paid mock not counted as free
    assert await arena.mock_access(db, user.id, unlimited=False) is None


@pytest.mark.asyncio
async def test_empty_bank(db: AsyncSession) -> None:
    user = await _user(db, 1)
    assert await arena.create_duel(db, user.id, None, is_random=True) is None
    assert await arena.create_mock(db, user.id, None) is None


# --- handlers ------------------------------------------------------------------------


def _callback(data: str) -> MagicMock:
    cb = MagicMock()
    cb.data = data
    cb.answer = AsyncMock()
    cb.message = MagicMock(spec=Message)
    cb.message.answer = AsyncMock()
    cb.message.edit_text = AsyncMock()
    cb.message.bot = MagicMock()
    cb.message.bot.send_message = AsyncMock()
    return cb


@pytest.mark.asyncio
async def test_handler_duel_result_notifies_both(db: AsyncSession) -> None:
    from app.bot.handlers.public import quiz as handler

    ali, vali = await _user(db, 11), await _user(db, 22)
    await _seed(db, 5)
    created = await arena.create_duel(db, ali.id, None, is_random=False)
    assert created is not None
    duel, ali_quiz = created
    await _play(db, ali_quiz.id, ali.id, right=1)
    vali_quiz = await arena.join_duel(db, duel, vali.id)
    await _play(db, vali_quiz.id, vali.id, right=5)

    cb = _callback("x")
    await handler.after_session_end(cb.message, db, vali_quiz, "uz")
    mine = cb.message.answer.call_args[0][0]
    assert "G'alaba" in mine or "g'alaba" in mine
    chat_id, text = cb.message.bot.send_message.call_args[0]
    assert chat_id == 11 and "raqib kuchliroq" in text


@pytest.mark.asyncio
async def test_handler_mock_answer_and_explanations(db: AsyncSession) -> None:
    from app.bot.handlers.public import quiz_arena as handler

    user = await _user(db, 1)
    user.language = "uz"
    await _seed(db, 1)
    mock = await arena.create_mock(db, user.id, None)
    assert mock is not None

    cb = _callback(f"mock:a:{mock.id}:0:B")
    await handler.handle_mock_answer(cb, db, user=user)
    assert "qabul qilindi" in cb.message.edit_text.call_args[0][0]
    result = cb.message.answer.call_args[0][0]
    assert "1/1" in result and "rasmiy emas" in result

    stale = _callback(f"mock:a:{mock.id}:0:B")
    await handler.handle_mock_answer(stale, db, user=user)
    stale.answer.assert_awaited_with(handler.tr("stale", "uz"))

    limit = _callback("mock:s:all")  # weekly free mock already used
    await handler.handle_mock_subject(limit, db, user=user)
    markup = limit.message.answer.call_args.kwargs["reply_markup"]
    assert markup.inline_keyboard[0][0].callback_data == "mock:buy"

    exp = _callback(f"mock:e:{mock.id}")
    await handler.handle_mock_explanations(exp, db, user=user)
    text = exp.message.answer.call_args[0][0]
    assert "izoh" in text and "Test manba" in text

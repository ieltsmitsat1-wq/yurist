"""Tests for the test engine (TZ F12.2–F12.3). Question texts are placeholders, not legal content."""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, MagicMock

import pytest
import pytest_asyncio
from aiogram.types import Message
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1 import quiz as api
from app.db.base import Base
from app.db.models.quiz import SESSION_FINISHED, SESSION_STOPPED, QuizQuestion
from app.db.models.user import User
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


async def _user(db: AsyncSession, tg: int = 1, name: str = "Ali Valiyev") -> User:
    user = User(telegram_id=tg, full_name=name)
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


def _question(n: int, subject: str = "Fan A", difficulty: int = 1) -> QuizQuestion:
    return QuizQuestion(
        subject=subject,
        question=f"Savol {n}",
        option_a="a",
        option_b="b",
        option_c="c",
        option_d="d",
        correct_option="B",
        explanation="izoh",
        source="Test manba",
        difficulty=difficulty,
    )


async def _seed(db: AsyncSession, count: int, **kw: object) -> None:
    db.add_all([_question(i, **kw) for i in range(count)])  # type: ignore[arg-type]
    await db.commit()


# --- service ------------------------------------------------------------------


def test_week_start_is_monday_tashkent() -> None:
    # Sunday 20:00 UTC is already Monday 01:00 in Tashkent
    assert qs.week_start(datetime(2026, 12, 13, 20, 0, tzinfo=UTC)) == date(2026, 12, 14)
    assert qs.week_start(datetime(2026, 12, 10, 8, 0, tzinfo=UTC)) == date(2026, 12, 7)


def test_validate_nickname() -> None:
    assert qs.validate_nickname("  Huquq   Ustasi ") == "Huquq Ustasi"
    assert qs.validate_nickname("a") is None
    assert qs.validate_nickname("x" * 21) is None
    assert qs.validate_nickname("<script>") is None


@pytest.mark.asyncio
async def test_start_session_empty_bank(db: AsyncSession) -> None:
    user = await _user(db)
    assert await qs.start_session(db, user.id, None) is None


@pytest.mark.asyncio
async def test_session_prefers_user_level_and_limits_size(db: AsyncSession) -> None:
    user = await _user(db)
    await _seed(db, 12, difficulty=1)
    await _seed(db, 5, difficulty=3)
    quiz = await qs.start_session(db, user.id, None)
    assert quiz is not None and len(quiz.ids) == qs.SESSION_SIZE
    difficulties = {(await db.get(QuizQuestion, i)).difficulty for i in quiz.ids}  # type: ignore[union-attr]
    assert difficulties == {1}


@pytest.mark.asyncio
async def test_scoring_streak_level_and_finish(db: AsyncSession) -> None:
    user = await _user(db)
    await _seed(db, 6)
    quiz = await qs.start_session(db, user.id, "Fan A", size=6)
    assert quiz is not None
    level_ups = []
    for _ in range(5):
        question = await qs.current_question(db, quiz)
        assert question is not None
        result = await qs.answer(db, quiz, question, "b")
        assert result.is_correct and result.points == qs.POINTS_PER_LEVEL
        level_ups.append(result.level_up)
    assert level_ups == [False, False, False, False, True]

    last = await qs.current_question(db, quiz)
    assert last is not None
    result = await qs.answer(db, quiz, last, "A")
    assert not result.is_correct and result.correct_option == "B" and result.finished
    assert quiz.status == SESSION_FINISHED and quiz.correct_count == 5

    profile = await qs.get_profile(db, user.id)
    assert profile.total_points == 50 and profile.week_points == 50
    assert profile.streak == 0 and profile.best_streak == 5 and profile.level == 2
    assert profile.week_answers == 6
    assert last.times_answered == 1 and last.times_correct == 0
    with pytest.raises(ValueError):
        await qs.answer(db, quiz, last, "E")


@pytest.mark.asyncio
async def test_weekly_counters_reset_on_new_week(db: AsyncSession) -> None:
    user = await _user(db)
    profile = await qs.get_profile(db, user.id)
    profile.week_points, profile.week_answers, profile.total_points = 40, 120, 90
    profile.week_start = date(2020, 1, 6)
    await db.commit()
    assert qs.weekly_left(profile, unlimited=False) == 0
    profile = await qs.get_profile(db, user.id)
    assert profile.week_points == 0 and profile.week_answers == 0 and profile.total_points == 90
    assert qs.weekly_left(profile, unlimited=False) == qs.WEEKLY_FREE_ANSWERS
    assert qs.weekly_left(profile, unlimited=True) is None


@pytest.mark.asyncio
async def test_nickname_uniqueness_and_leaderboard(db: AsyncSession) -> None:
    ali = await _user(db, 1, "Ali Valiyev")
    vali = await _user(db, 2, "Vali Aliyev")
    assert await qs.set_nickname(db, ali.id, "Chempion") is None
    assert await qs.set_nickname(db, vali.id, "chempion") == "taken"
    assert await qs.set_nickname(db, vali.id, "!") == "invalid"
    for user, points in ((ali, 30), (vali, 50)):
        profile = await qs.get_profile(db, user.id)
        profile.total_points = profile.week_points = points
    await db.commit()
    board = await qs.leaderboard(db, weekly=True)
    assert board == [("Vali***", 50), ("Chempion", 30)]  # surname hidden without nickname


@pytest.mark.asyncio
async def test_stop_session(db: AsyncSession) -> None:
    user = await _user(db)
    await _seed(db, 3)
    quiz = await qs.start_session(db, user.id, None)
    assert quiz is not None
    await qs.stop_session(db, quiz)
    assert quiz.status == SESSION_STOPPED
    assert await qs.current_question(db, quiz) is None


@pytest.mark.asyncio
async def test_week_compare_buckets_by_tashkent_day(db: AsyncSession) -> None:
    from app.db.models.quiz import QuizAnswer

    user = await _user(db)
    await _seed(db, 1)
    quiz = await qs.start_session(db, user.id, None)
    assert quiz is not None
    now = datetime(2026, 12, 10, 8, 0, tzinfo=UTC)  # Thursday; week starts Mon 7 Dec
    stamps = [
        (datetime(2026, 12, 6, 20, 0, tzinfo=UTC), True),  # Mon 7 Dec 01:00 Tashkent → this week
        (datetime(2026, 12, 6, 18, 0, tzinfo=UTC), False),  # Sun 6 Dec 23:00 → last week Sunday
        (datetime(2026, 12, 1, 10, 0, tzinfo=UTC), True),  # Tue last week
        (datetime(2026, 11, 20, 10, 0, tzinfo=UTC), True),  # older → ignored
    ]
    for i, (stamp, ok) in enumerate(stamps):
        answer = QuizAnswer(
            session_id=quiz.id, user_id=user.id, question_id=i + 1000, chosen_option="A", is_correct=ok
        )
        answer.created_at = stamp
        db.add(answer)
    await db.commit()

    compare = await qs.week_compare(db, user.id, now=now)
    assert [d.answered for d in compare.this_week] == [1, 0, 0, 0, 0, 0, 0]
    assert [d.answered for d in compare.last_week] == [0, 1, 0, 0, 0, 0, 1]
    assert compare.percent(compare.this_week) == 100 and compare.percent(compare.last_week) == 50
    assert compare.active_days(compare.last_week) == 2


def test_stats_chart_rows() -> None:
    from app.bot.handlers.public.quiz import stats_chart

    last = [qs.DayStat(date(2026, 11, 30 + i) if i < 1 else date(2026, 12, i), answered=i) for i in range(7)]
    this = [qs.DayStat(date(2026, 12, 7 + i), answered=12 if i == 2 else 0) for i in range(7)]
    chart = stats_chart(qs.WeekCompare(last_week=last, this_week=this), "uz").splitlines()
    assert len(chart) == 7 and chart[0].startswith("Du") and chart[6].startswith("Ya")
    assert "██████  12" in chart[2]  # peak gets a full bar
    assert "█·····   1" in chart[1]  # small non-zero still visible


# --- admin API ---------------------------------------------------------------


def test_parse_csv_valid_and_invalid_rows() -> None:
    csv_text = (
        "﻿subject,topic,question,option_a,option_b,option_c,option_d,correct_option,"
        "explanation,source,lex_url,difficulty\n"
        "Fan A,,Savol 1,a,b,c,d,b,izoh,Test manba,,2\n"
        "Fan A,,Savol 2,a,b,c,d,E,izoh,Test manba,,1\n"
        "Fan A,,Savol 3,a,b,c,d,A,izoh,,,1\n"
    )
    valid, errors = api.parse_csv(csv_text)
    assert len(valid) == 1 and valid[0].correct_option == "B" and valid[0].difficulty == 2
    assert len(errors) == 2
    assert "3-qator" in errors[0] and "correct_option" in errors[0]
    assert "source" in errors[1]


def test_parse_csv_missing_columns() -> None:
    valid, errors = api.parse_csv("subject,question\nA,B\n")
    assert valid == [] and "yetishmaydi" in errors[0]


@pytest.mark.asyncio
async def test_api_crud_import_reports_and_stats(db: AsyncSession) -> None:
    user = await _user(db)
    created = await api.create_question(
        api.QuestionIn(
            subject="Fan A", question="Savol X", option_a="a", option_b="b", option_c="c",
            option_d="d", correct_option="C", explanation="izoh", source="Test manba",
        ),
        db,
    )
    imported = await api.import_questions(
        api.ImportIn(
            csv_text="subject,question,option_a,option_b,option_c,option_d,correct_option,explanation,source\n"
            "Fan B,Savol Y,a,b,c,d,D,izoh,Test manba\n"
        ),
        db,
    )
    assert imported == {"created": 1, "errors": []}

    await qs.report_question(db, created["id"], user.id, "javob noto'g'ri")
    reports = await api.list_reports(db)
    assert len(reports) == 1 and reports[0]["question"]["id"] == created["id"]
    listed = await api.list_questions(db)
    assert {q["open_reports"] for q in listed if q["id"] == created["id"]} == {1}

    await api.update_report(reports[0]["id"], api.ReportUpdate(status="resolved"), db)
    stats = await api.quiz_stats(db)
    assert stats["questions"] == 2 and stats["open_reports"] == 0
    assert {s["name"] for s in stats["subjects"]} == {"Fan A", "Fan B"}

    with pytest.raises(ValidationError):
        api.QuestionIn(
            subject="Fan", question="Savol", option_a="a", option_b="b", option_c="c",
            option_d="d", correct_option="A", explanation="izoh", source="",
        )


# --- bot handler ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_bot_answer_flow_and_stale_click(db: AsyncSession) -> None:
    from app.bot.handlers.public import quiz as handler

    user = await _user(db)
    user.language = "uz"
    await _seed(db, 2)
    quiz = await qs.start_session(db, user.id, None)
    assert quiz is not None
    first = await qs.current_question(db, quiz)
    assert first is not None

    def callback(data: str) -> MagicMock:
        cb = MagicMock()
        cb.data = data
        cb.answer = AsyncMock()
        cb.message = MagicMock(spec=Message)
        cb.message.edit_text = AsyncMock()
        cb.message.answer = AsyncMock()
        return cb

    cb = callback(f"quiz:a:{quiz.id}:{first.id}:B")
    await handler.handle_answer(cb, db, user=user)
    text = cb.message.edit_text.call_args[0][0]
    assert "To'g'ri" in text and "Test manba" in text
    buttons = [b.callback_data for row in cb.message.edit_text.call_args.kwargs["reply_markup"].inline_keyboard for b in row]
    assert f"quiz:n:{quiz.id}:{first.id}" in buttons and f"quiz:r:{first.id}" in buttons

    stale = callback(f"quiz:a:{quiz.id}:{first.id}:B")  # same question clicked again
    await handler.handle_answer(stale, db, user=user)
    stale.answer.assert_awaited_with(handler.tr("stale", "uz"))
    stale.message.edit_text.assert_not_called()

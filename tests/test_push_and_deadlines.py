"""Tests for F14 push content (daily quiz, opt-out, broadcast) and F6.4 lawyer deadlines."""

from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime, timedelta

import pytest
from aiogram.types import InlineKeyboardMarkup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models.deadline import LawyerDeadline
from app.db.models.push import (
    PUSH_KIND_DAILY_QUIZ,
    PUSH_KIND_DID_YOU_KNOW,
    DailyQuestion,
    PushDelivery,
)
from app.db.models.user import User
from app.services import deadline_service, push_service
from app.services.push_service import TASHKENT_TZ, LegalFact

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [t for name, t in Base.metadata.tables.items() if name != "legal_chunks"]


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(push_service, "SEND_INTERVAL_SECONDS", 0)


async def _users(session: AsyncSession, *tg_ids: int) -> list[User]:
    users = [User(telegram_id=tg, full_name=f"U{tg}") for tg in tg_ids]
    session.add_all(users)
    await session.commit()
    return users


async def _question(session: AsyncSession) -> DailyQuestion:
    q = DailyQuestion(
        law_title="Test kodeksi",
        question="Savol <matni>?",
        option_a="a",
        option_b="b",
        option_c="c",
        option_d="d",
        correct_option="B",
        explanation="Izoh",
        source="Test kodeksi, 1-modda",
        lex_url="https://lex.uz/docs/1",
    )
    session.add(q)
    await session.commit()
    return q


def _even_day_now() -> datetime:
    """A UTC moment whose Tashkent date has an even ordinal (quiz day)."""
    day = date(2026, 12, 8)
    if day.toordinal() % 2:
        day += timedelta(days=1)
    return datetime(day.year, day.month, day.day, 5, 0, tzinfo=UTC)


class Recorder:
    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []

    async def __call__(self, chat_id: int, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
        self.sent.append((chat_id, text))


# ---------------------------------------------------------------- push


@pytest.mark.asyncio
async def test_toggle_and_opt_out(session: AsyncSession) -> None:
    (user,) = await _users(session, 1001)
    setting = await push_service.get_push_setting(session, user.id)
    assert push_service.setting_states(setting) == {PUSH_KIND_DAILY_QUIZ: True, PUSH_KIND_DID_YOU_KNOW: True}
    setting = await push_service.toggle_push(session, user.id, PUSH_KIND_DAILY_QUIZ)
    assert setting.daily_quiz is False
    with pytest.raises(ValueError):
        await push_service.set_push_enabled(session, user.id, "bogus", True)


@pytest.mark.asyncio
async def test_daily_push_sends_once_and_respects_opt_out(session: AsyncSession) -> None:
    a, b, c = await _users(session, 2001, 2002, 2003)
    await _question(session)
    await push_service.set_push_enabled(session, b.id, PUSH_KIND_DAILY_QUIZ, False)
    await push_service.mark_blocked(session, c.id)

    rec = Recorder()
    now = _even_day_now()
    assert await push_service.run_daily_push(session, rec, now=now) == 1
    assert [chat for chat, _ in rec.sent] == [2001]
    assert "Savol &lt;matni&gt;?" in rec.sent[0][1]  # HTML-escaped

    # Re-running the same day sends nothing new.
    assert await push_service.run_daily_push(session, rec, now=now) == 0
    deliveries = (await session.execute(select(PushDelivery))).scalars().all()
    assert len(deliveries) == 1 and deliveries[0].user_id == a.id


@pytest.mark.asyncio
async def test_quiz_day_without_questions_falls_back_to_fact(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _users(session, 3001)

    async def fake_fact(_: AsyncSession, __: date) -> LegalFact:
        return LegalFact("Mehnat kodeksi", "1-modda", "Matn " * 300, "https://lex.uz/docs/2")

    monkeypatch.setattr(push_service, "pick_fact", fake_fact)
    rec = Recorder()
    assert await push_service.run_daily_push(session, rec, now=_even_day_now()) == 1
    text = rec.sent[0][1]
    assert text.startswith("💡 <b>Bilasizmi?")
    assert "Manba: Mehnat kodeksi, 1-modda" in text and "…" in text


@pytest.mark.asyncio
async def test_blocked_user_is_marked(session: AsyncSession) -> None:
    from aiogram.exceptions import TelegramForbiddenError
    from aiogram.methods import SendMessage

    (user,) = await _users(session, 4001)
    await _question(session)

    async def forbidden(chat_id: int, text: str, markup: InlineKeyboardMarkup) -> None:
        raise TelegramForbiddenError(method=SendMessage(chat_id=chat_id, text=text), message="blocked")

    assert await push_service.run_daily_push(session, forbidden, now=_even_day_now()) == 0
    setting = await push_service.get_push_setting(session, user.id)
    assert setting.is_blocked is True


@pytest.mark.asyncio
async def test_record_answer_first_answer_counts(session: AsyncSession) -> None:
    (user,) = await _users(session, 5001)
    q = await _question(session)
    first = await push_service.record_answer(session, user.id, q, "a")
    assert first.is_correct is False and first.already_answered is False
    second = await push_service.record_answer(session, user.id, q, "B")
    assert second.already_answered is True and second.is_correct is False
    assert await push_service.quiz_stats(session, q.id) == (1, 0)
    assert "To'g'ri javob: <b>B</b>" in push_service.format_answer_feedback(q, second)


def test_kind_alternates_by_day() -> None:
    day = date(2026, 12, 8)
    assert {push_service.kind_for_day(day), push_service.kind_for_day(day + timedelta(days=1))} == {
        PUSH_KIND_DAILY_QUIZ,
        PUSH_KIND_DID_YOU_KNOW,
    }


# ---------------------------------------------------------------- deadlines

NOW = datetime(2026, 12, 8, 6, 0, tzinfo=UTC)  # 11:00 in Tashkent


def test_parse_deadline_with_time() -> None:
    parsed = deadline_service.parse_deadline("Sud majlisi 25.12, soat 10:00", now=NOW)
    assert parsed is not None
    assert parsed.title == "Sud majlisi"
    assert parsed.due_at == datetime(2026, 12, 25, 10, 0, tzinfo=TASHKENT_TZ)


def test_parse_deadline_rolls_past_date_to_next_year_and_defaults_time() -> None:
    parsed = deadline_service.parse_deadline("Apellyatsiya 15.01", now=NOW)
    assert parsed is not None
    assert parsed.due_at == datetime(2027, 1, 15, 9, 0, tzinfo=TASHKENT_TZ)


@pytest.mark.parametrize("text", ["hech qanday sana yo'q", "Majlis 31.02.2027", "Majlis 10:00"])
def test_parse_deadline_rejects_invalid(text: str) -> None:
    assert deadline_service.parse_deadline(text, now=NOW) is None


@pytest.mark.asyncio
async def test_reminders_fire_once_per_stage(session: AsyncSession) -> None:
    parsed = deadline_service.parse_deadline("Majlis 11.12.2026 10:00", now=NOW)
    assert parsed is not None
    await deadline_service.create_deadline(session, 777, parsed)
    rec = Recorder()

    # 08.12 11:00 local: 2 days 23h left -> 3-day reminder, only once.
    assert await deadline_service.send_due_reminders(session, rec, now=NOW) == 1
    assert await deadline_service.send_due_reminders(session, rec, now=NOW + timedelta(hours=1)) == 0
    # 10.12 11:00 local: under one day left -> "Ertaga".
    assert await deadline_service.send_due_reminders(session, rec, now=NOW + timedelta(days=2)) == 1
    # 11.12 08:30 local -> "Bugun".
    day_of = datetime(2026, 12, 11, 8, 30, tzinfo=TASHKENT_TZ)
    assert await deadline_service.send_due_reminders(session, rec, now=day_of) == 1
    assert await deadline_service.send_due_reminders(session, rec, now=day_of + timedelta(minutes=5)) == 0

    assert [text.split("</b>")[0] for _, text in rec.sent] == [
        "⏰ <b>3 kun qoldi:",
        "⏰ <b>Ertaga:",
        "⏰ <b>Bugun:",
    ]
    assert all(chat == 777 for chat, _ in rec.sent)


@pytest.mark.asyncio
async def test_late_created_deadline_skips_earlier_stages(session: AsyncSession) -> None:
    parsed = deadline_service.parse_deadline("Hujjat topshirish 08.12.2026 18:00", now=NOW)
    assert parsed is not None
    await deadline_service.create_deadline(session, 778, parsed)
    rec = Recorder()
    assert await deadline_service.send_due_reminders(session, rec, now=NOW) == 1
    assert "Bugun" in rec.sent[0][1]
    deadline = (await session.execute(select(LawyerDeadline))).scalar_one()
    assert deadline.reminded_3d and deadline.reminded_1d and deadline.reminded_day


@pytest.mark.asyncio
async def test_list_upcoming_only_own_and_open(session: AsyncSession) -> None:
    for owner, text in [(1, "A 20.12.2026"), (1, "B 15.12.2026"), (2, "C 16.12.2026")]:
        parsed = deadline_service.parse_deadline(text, now=NOW)
        assert parsed is not None
        await deadline_service.create_deadline(session, owner, parsed)
    items = await deadline_service.list_upcoming(session, 1, now=NOW)
    assert [d.title for d in items] == ["B", "A"]
    assert await deadline_service.get_owned(session, items[0].id, 2) is None

"""Tests for the Universitet section (F12.8): applications, groups, timetable parsing, attendance."""

from collections.abc import AsyncGenerator
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot.handlers.public import university as handler
from app.db.base import Base
from app.db.models.university import UNI_ACTIVE, UNI_PENDING, UNI_REJECTED, UniGroup, University
from app.db.models.user import User
from app.services import university_service as us

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [t for name, t in Base.metadata.tables.items() if name != "legal_chunks"]
MONDAY = date(2026, 12, 7)


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


async def _user(session: AsyncSession, tg: int) -> User:
    user = User(telegram_id=tg, full_name=f"U{tg}", phone_number="+998900000000")
    session.add(user)
    await session.commit()
    return user


async def _university(session: AsyncSession, tg: int = 1) -> tuple[User, University]:
    coordinator = await _user(session, tg)
    university = await us.apply(session, coordinator, "Test universiteti", "Toshkent", "O'quv bo'limi")
    approved = await us.moderate(session, university.id, True)
    assert approved is not None
    return coordinator, approved


async def _group(session: AsyncSession, university: University) -> UniGroup:
    group = await us.create_group(session, university, "HQ-101")
    assert group is not None
    return group


def _callback(data: str, from_id: int = 1) -> MagicMock:
    cb = MagicMock()
    cb.data = data
    cb.answer = AsyncMock()
    cb.from_user = MagicMock(id=from_id, full_name="Moderator")
    cb.message = MagicMock(spec=Message)
    cb.message.answer = AsyncMock()
    cb.message.edit_text = AsyncMock()
    cb.message.edit_reply_markup = AsyncMock()
    cb.message.text = "card"
    cb.message.html_text = "card"
    return cb


class _State:
    def __init__(self) -> None:
        self.data: dict[str, object] = {}

    async def get_data(self) -> dict[str, object]:
        return dict(self.data)

    async def update_data(self, **kw: object) -> dict[str, object]:
        self.data.update(kw)
        return dict(self.data)

    async def set_state(self, state: object) -> None:
        return None

    async def clear(self) -> None:
        self.data = {}


# ---------------------------------------------------------------- timetable parsing


@pytest.mark.parametrize(
    ("word", "day"),
    [("Du", 0), ("dushanba", 0), ("Se", 1), ("Cho", 2), ("Chorshanba", 2), ("Pa", 3), ("Ju", 4), ("Sh", 5),
     ("Shanba", 5), ("Ya", 6), ("Пн", 0), ("Понедельник", 0), ("ср", 2), ("Пятница", 4), ("вс", 6), ("xyz", None)],
)  # fmt: skip
def test_parse_weekday(word: str, day: int | None) -> None:
    assert us.parse_weekday(word) == day


def test_parse_schedule_lines_rooms_and_errors() -> None:
    lessons, errors = us.parse_schedule(
        "Cho 13:30 Jinoyat huquqi, 3-bino 110\n"
        "Du 8.30 Fuqarolik huquqi, 204-xona\n"
        "\n"
        "Du 10:00 Konstitutsiyaviy huquq\n"
        "bugun dars yo'q\n"
        "Pa 25:00 Tarix\n"
    )
    assert [(lesson.weekday, lesson.start_time, lesson.subject, lesson.room) for lesson in lessons] == [
        (0, "08:30", "Fuqarolik huquqi", "204-xona"),
        (0, "10:00", "Konstitutsiyaviy huquq", None),
        (2, "13:30", "Jinoyat huquqi", "3-bino 110"),
    ]
    assert errors == ["5-qator: kun va vaqt topilmadi", "6-qator: vaqt noto'g'ri"]


# ---------------------------------------------------------------- service


async def test_application_moderation_and_reapply(session: AsyncSession) -> None:
    coordinator = await _user(session, 1)
    university = await us.apply(session, coordinator, "A", "Samarqand", "Dekan")
    assert university.status == UNI_PENDING
    assert await us.create_group(session, university, "G") is None  # not connected yet
    rejected = await us.moderate(session, university.id, False, "Ma'lumot to'liq emas")
    assert rejected is not None and rejected.status == UNI_REJECTED
    again = await us.apply(session, coordinator, "A universiteti", "Samarqand", "Dekan")
    assert again.id == university.id and again.status == UNI_PENDING and again.reject_reason is None


async def test_join_codes_and_one_group_per_university(session: AsyncSession) -> None:
    _, university = await _university(session)
    first = await _group(session, university)
    second = await us.create_group(session, university, "HQ-102")
    assert second is not None
    student = await _user(session, 2)

    assert (await us.join(session, student, "NOPE", "Ali Valiyev"))[0] == "not_found"
    assert (await us.join(session, student, first.invite_code.lower(), "Ali Valiyev"))[0] == "ok"
    assert (await us.join(session, student, second.invite_code, "Ali Valiyev"))[0] == "already"
    assert [g.id for g, _ in await us.memberships(session, student)] == [first.id]


async def test_own_group_only_for_coordinator(session: AsyncSession) -> None:
    coordinator, university = await _university(session)
    group = await _group(session, university)
    other = await _user(session, 7)
    assert await us.own_group(session, coordinator, group.id) is not None
    assert await us.own_group(session, other, group.id) is None


async def test_new_schedule_keeps_attendance_history(session: AsyncSession) -> None:
    _, university = await _university(session)
    group = await _group(session, university)
    student = await _user(session, 2)
    await us.join(session, student, group.invite_code, "Ali Valiyev")

    lessons, _ = us.parse_schedule("Du 08:30 Fuqarolik huquqi")
    await us.replace_schedule(session, group, lessons)
    old = (await us.lessons_of(session, group.id))[0]
    await us.save_attendance(session, old, MONDAY, set())

    lessons, _ = us.parse_schedule("Se 09:00 Tarix\nSe 10:30 Falsafa")
    assert await us.replace_schedule(session, group, lessons) == 2
    assert [lesson.subject for lesson in await us.lessons_of(session, group.id)] == ["Tarix", "Falsafa"]
    report = await us.attendance_report(session, group, "2026-12")
    assert (report[0].present, report[0].lessons) == (1, 1)


async def test_attendance_overwrite_and_report(session: AsyncSession) -> None:
    _, university = await _university(session)
    group = await _group(session, university)
    a, b = await _user(session, 2), await _user(session, 3)
    await us.join(session, a, group.invite_code, "Ali")
    await us.join(session, b, group.invite_code, "Vali")
    lessons, _ = us.parse_schedule("Du 08:30 Fuqarolik huquqi\nDu 10:00 Tarix")
    await us.replace_schedule(session, group, lessons)
    first, second = await us.lessons_of(session, group.id, 0)

    assert await us.save_attendance(session, first, MONDAY, {b.id}) == (1, 1)
    assert await us.save_attendance(session, first, MONDAY, set()) == (2, 0)
    await us.save_attendance(session, second, MONDAY, {a.id})
    await us.save_attendance(session, second, date(2026, 11, 30), {a.id})  # other month

    report = {row.student.user_id: row for row in await us.attendance_report(session, group, "2026-12")}
    assert (report[a.id].present, report[a.id].lessons) == (1, 2)
    assert (report[b.id].present, report[b.id].lessons) == (2, 2)


def test_format_lessons_escapes_and_groups_by_day() -> None:
    lessons, _ = us.parse_schedule("Se 09:00 <b>X</b>\nDu 08:00 A & B, 1-xona")
    from app.db.models.university import UniLesson

    rows = [UniLesson(group_id=1, weekday=d.weekday, start_time=d.start_time, subject=d.subject, room=d.room) for d in lessons]
    text = us.format_lessons(rows)
    assert text.index("Dushanba") < text.index("Seshanba")
    assert "&lt;b&gt;X&lt;/b&gt;" in text and "A &amp; B" in text and "1-xona" in text


# ---------------------------------------------------------------- handlers


async def test_moderation_requires_staff(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    coordinator = await _user(session, 1)
    university = await us.apply(session, coordinator, "A", "B", "C")
    monkeypatch.setattr(handler, "is_staff", AsyncMock(return_value=False))
    bot = MagicMock()
    bot.send_message = AsyncMock()
    await handler.cb_moderate(_callback(f"uni:mod:ok:{university.id}", from_id=9), session, bot)
    assert university.status == UNI_PENDING
    bot.send_message.assert_not_awaited()


async def test_approval_notifies_coordinator(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    coordinator = await _user(session, 1)
    university = await us.apply(session, coordinator, "A", "B", "C")
    monkeypatch.setattr(handler, "is_staff", AsyncMock(return_value=True))
    bot = MagicMock()
    bot.send_message = AsyncMock()
    await handler.cb_moderate(_callback(f"uni:mod:ok:{university.id}", from_id=9), session, bot)
    assert university.status == UNI_ACTIVE
    assert bot.send_message.await_args is not None
    assert bot.send_message.await_args.args[0] == coordinator.telegram_id


async def test_attendance_flow_marks_absent(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(handler, "today_tashkent", lambda: MONDAY)
    coordinator, university = await _university(session)
    group = await _group(session, university)
    a, b = await _user(session, 2), await _user(session, 3)
    await us.join(session, a, group.invite_code, "Ali")
    await us.join(session, b, group.invite_code, "Vali")
    lessons, _ = us.parse_schedule("Du 08:30 Fuqarolik huquqi")
    await us.replace_schedule(session, group, lessons)
    lesson = (await us.lessons_of(session, group.id))[0]
    state = _State()

    await handler.cb_attendance_lesson(_callback(f"uni:al:{lesson.id}"), state, session, user=coordinator)  # type: ignore[arg-type]
    await handler.cb_attendance_toggle(_callback(f"uni:at:{lesson.id}:{b.id}"), state, session, user=coordinator)  # type: ignore[arg-type]
    await handler.cb_attendance_save(_callback(f"uni:as:{lesson.id}"), state, session, user=coordinator)  # type: ignore[arg-type]

    report = {row.student.user_id: row for row in await us.attendance_report(session, group, "2026-12")}
    assert (report[a.id].present, report[b.id].present) == (1, 0)


async def test_attendance_rejected_for_other_user(session: AsyncSession) -> None:
    _, university = await _university(session)
    group = await _group(session, university)
    lessons, _ = us.parse_schedule("Du 08:30 Tarix")
    await us.replace_schedule(session, group, lessons)
    lesson = (await us.lessons_of(session, group.id))[0]
    stranger = await _user(session, 8)
    cb = _callback(f"uni:al:{lesson.id}", from_id=8)

    await handler.cb_attendance_lesson(cb, _State(), session, user=stranger)  # type: ignore[arg-type]

    cb.message.answer.assert_not_awaited()


async def test_week_schedule_only_for_members(session: AsyncSession) -> None:
    _, university = await _university(session)
    group = await _group(session, university)
    member, outsider = await _user(session, 2), await _user(session, 3)
    await us.join(session, member, group.invite_code, "Ali")

    cb = _callback(f"uni:wk:{group.id}")
    await handler.cb_week(cb, session, user=outsider)
    cb.message.answer.assert_not_awaited()

    cb = _callback(f"uni:wk:{group.id}")
    await handler.cb_week(cb, session, user=member)
    cb.message.answer.assert_awaited()

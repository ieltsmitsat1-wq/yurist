"""Tests for the Ustoz section (F12.7): profiles, requests, groups, attendance, homework, fee records."""

from collections.abc import AsyncGenerator
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot.handlers.public import teacher as handler
from app.db.base import Base
from app.db.models.teacher import (
    PROFILE_ACTIVE,
    PROFILE_PENDING,
    PROFILE_REJECTED,
    REQUEST_ACCEPTED,
    REQUEST_PENDING,
    TeacherGroup,
    TeacherProfile,
)
from app.db.models.user import User
from app.services import teacher_service as ts

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [t for name, t in Base.metadata.tables.items() if name != "legal_chunks"]
DAY = date(2026, 12, 8)


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


async def _user(session: AsyncSession, tg: int, phone: str | None = "+998900000000") -> User:
    user = User(telegram_id=tg, full_name=f"U{tg}", phone_number=phone)
    session.add(user)
    await session.commit()
    return user


def _draft(subject: str = "Matematika") -> ts.ProfileDraft:
    return ts.ProfileDraft(
        full_name="Ali Valiyev",
        subject=subject,
        region="Samarqand",
        experience="8 yil",
        bio="Milliy sertifikatga tayyorlayman, haftada 3 dars.",
        price="oyiga 400 ming",
    )


async def _teacher(session: AsyncSession, tg: int = 1, subject: str = "Matematika") -> tuple[User, TeacherProfile]:
    user = await _user(session, tg)
    profile = await ts.save_profile(session, user, _draft(subject))
    approved = await ts.moderate_profile(session, profile.id, True)
    assert approved is not None
    return user, approved


async def _group(session: AsyncSession, teacher: TeacherProfile, fee: int = 400_000) -> TeacherGroup:
    group = await ts.create_group(session, teacher, "11-sinf", "Du, Cho, Ju 15:00", fee)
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


def _bot() -> MagicMock:
    bot = MagicMock()
    bot.send_message = AsyncMock()
    return bot


class _State:
    """Minimal in-memory FSMContext stand-in."""

    def __init__(self) -> None:
        self.data: dict[str, object] = {}
        self.state: object = None

    async def get_data(self) -> dict[str, object]:
        return dict(self.data)

    async def update_data(self, **kw: object) -> dict[str, object]:
        self.data.update(kw)
        return dict(self.data)

    async def set_state(self, state: object) -> None:
        self.state = state

    async def clear(self) -> None:
        self.data, self.state = {}, None


# ---------------------------------------------------------------- service


async def test_profile_moderation_and_edit_goes_back_to_pending(session: AsyncSession) -> None:
    user = await _user(session, 1)
    profile = await ts.save_profile(session, user, _draft())
    assert profile.status == PROFILE_PENDING
    assert await ts.moderate_profile(session, profile.id, False, "Ma'lumot to'liq emas") is not None
    assert profile.status == PROFILE_REJECTED and profile.reject_reason
    assert await ts.moderate_profile(session, profile.id, True) is None  # already decided

    edited = await ts.save_profile(session, user, _draft("Fizika"))
    assert edited.id == profile.id and edited.status == PROFILE_PENDING and edited.reject_reason is None
    assert edited.subject == "Fizika"


async def test_list_teachers_filters_active_and_subject(session: AsyncSession) -> None:
    viewer = await _user(session, 9)
    await _teacher(session, 1, "Matematika")
    await _teacher(session, 2, "Fizika")
    pending_user = await _user(session, 3)
    await ts.save_profile(session, pending_user, _draft())

    _, total = await ts.list_teachers(session, None, viewer.id)
    assert total == 2
    profile, total = await ts.list_teachers(session, "Fizika", viewer.id)
    assert total == 1 and profile is not None and profile.subject == "Fizika"
    profile, _ = await ts.list_teachers(session, None, viewer.id, offset=2)
    assert profile is None


async def test_course_request_flow(session: AsyncSession) -> None:
    teacher_user, teacher = await _teacher(session)
    student = await _user(session, 2)

    assert (await ts.request_course(session, teacher_user, teacher.id, "salom"))[0] == "own"
    code, request = await ts.request_course(session, student, teacher.id, "11-sinf, sertifikat")
    assert code == "ok" and request is not None
    assert (await ts.request_course(session, student, teacher.id, "yana"))[0] == "exists"
    assert len(await ts.pending_requests(session, teacher.id)) == 1

    assert await ts.answer_request(session, student, request.id, True) is None  # not the teacher
    declined = await ts.answer_request(session, teacher_user, request.id, False)
    assert declined is not None
    # a declined student may ask again
    code, again = await ts.request_course(session, student, teacher.id, "qayta")
    assert code == "ok" and again is not None and again.id == request.id and again.status == REQUEST_PENDING
    accepted = await ts.answer_request(session, teacher_user, request.id, True)
    assert accepted is not None and accepted.status == REQUEST_ACCEPTED


async def test_group_needs_active_teacher(session: AsyncSession) -> None:
    user = await _user(session, 1)
    profile = await ts.save_profile(session, user, _draft())
    assert await ts.create_group(session, profile, "G", "Du", 0) is None


async def test_join_group_codes(session: AsyncSession) -> None:
    teacher_user, teacher = await _teacher(session)
    group = await _group(session, teacher)
    student = await _user(session, 2)

    assert (await ts.join_group(session, student, "NOPE"))[0] == "not_found"
    assert (await ts.join_group(session, teacher_user, group.invite_code))[0] == "own"
    assert (await ts.join_group(session, student, group.invite_code.lower()))[0] == "ok"
    assert (await ts.join_group(session, student, group.invite_code))[0] == "already"
    assert [g.id for g, _ in await ts.student_groups(session, student)] == [group.id]
    assert await ts.leave_group(session, student, group.id)
    assert await ts.student_groups(session, student) == []


async def test_attendance_and_fees_stats(session: AsyncSession) -> None:
    _, teacher = await _teacher(session)
    group = await _group(session, teacher)
    a, b = await _user(session, 2), await _user(session, 3)
    for student in (a, b):
        await ts.join_group(session, student, group.invite_code)

    assert await ts.save_attendance(session, group, DAY, {b.id}) == (1, 1)
    assert await ts.save_attendance(session, group, DAY, set()) == (2, 0)  # re-saving the day overwrites it
    await ts.save_attendance(session, group, date(2026, 12, 9), {a.id})
    await ts.save_attendance(session, group, date(2026, 11, 30), {a.id})  # other month

    outsider = await _user(session, 4)
    assert await ts.toggle_fee(session, group, outsider.id, "2026-12") is None
    assert await ts.toggle_fee(session, group, a.id, "2026-12") is True

    stats = {s.user.id: s for s in await ts.member_stats(session, group, "2026-12")}
    assert (stats[a.id].present, stats[a.id].lessons, stats[a.id].paid) == (1, 2, True)
    assert (stats[b.id].present, stats[b.id].lessons, stats[b.id].paid) == (2, 2, False)

    assert await ts.toggle_fee(session, group, a.id, "2026-12") is False
    stats = {s.user.id: s for s in await ts.member_stats(session, group, "2026-12")}
    assert stats[a.id].paid is False


async def test_own_group_only_for_its_teacher(session: AsyncSession) -> None:
    teacher_user, teacher = await _teacher(session)
    group = await _group(session, teacher)
    other = await _user(session, 5)
    assert await ts.own_group(session, teacher_user, group.id) is not None
    assert await ts.own_group(session, other, group.id) is None


@pytest.mark.parametrize(("text", "fee"), [("0", 0), ("bepul", 0), ("400 ming", 400_000), ("1,5 mln", 1_500_000)])
def test_parse_fee(text: str, fee: int) -> None:
    assert handler.parse_fee(text) == fee


def test_parse_fee_rejects_garbage() -> None:
    assert handler.parse_fee("bilmadim") is None


def test_format_profile_escapes_html() -> None:
    profile = TeacherProfile(
        user_id=1, full_name="<i>X</i>", subject="Fizika", region="Navoiy", experience="1", bio="a & b", price="—"
    )
    text = ts.format_profile(profile)
    assert "&lt;i&gt;X&lt;/i&gt;" in text and "a &amp; b" in text


# ---------------------------------------------------------------- handlers


async def test_profile_moderation_requires_staff(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    user = await _user(session, 1)
    profile = await ts.save_profile(session, user, _draft())
    monkeypatch.setattr(handler, "is_staff", AsyncMock(return_value=False))
    bot = _bot()
    await handler.cb_moderate(_callback(f"tch:mod:ok:{profile.id}", from_id=7), session, bot)
    assert profile.status == PROFILE_PENDING
    bot.send_message.assert_not_awaited()


async def test_profile_approval_notifies_teacher(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    user = await _user(session, 1)
    profile = await ts.save_profile(session, user, _draft())
    monkeypatch.setattr(handler, "is_staff", AsyncMock(return_value=True))
    bot = _bot()
    await handler.cb_moderate(_callback(f"tch:mod:ok:{profile.id}", from_id=7), session, bot)
    assert profile.status == PROFILE_ACTIVE
    assert bot.send_message.await_args is not None
    assert bot.send_message.await_args.args[0] == user.telegram_id


async def test_homework_is_sent_to_every_member(session: AsyncSession) -> None:
    teacher_user, teacher = await _teacher(session)
    group = await _group(session, teacher)
    students = [await _user(session, tg) for tg in (2, 3)]
    for student in students:
        await ts.join_group(session, student, group.invite_code)
    state = _State()
    await state.update_data(hw_group=group.id)
    message = MagicMock(spec=Message)
    message.text = "12-mashq, 45-bet"
    message.answer = AsyncMock()
    bot = _bot()

    await handler.handle_homework(message, state, session, bot, user=teacher_user)  # type: ignore[arg-type]

    recipients = {call.args[0] for call in bot.send_message.await_args_list}
    assert recipients == {2, 3}
    homework = await ts.latest_homework(session, group.id)
    assert homework is not None and homework.text == "12-mashq, 45-bet"


async def test_homework_is_posted_to_linked_telegram_group(session: AsyncSession) -> None:
    from app.db.models.group_chat import LINK_TEACHER, BotGroup, BotGroupLink

    teacher_user, teacher = await _teacher(session)
    group = await _group(session, teacher)
    session.add_all(
        [
            BotGroup(chat_id=-100500, title="11-sinf chat"),
            BotGroupLink(chat_id=-100500, kind=LINK_TEACHER, ref_id=group.id, linked_by_user_id=teacher_user.id),
            BotGroup(chat_id=-100600, title="eski chat", is_active=False),
            BotGroupLink(chat_id=-100600, kind=LINK_TEACHER, ref_id=group.id, linked_by_user_id=teacher_user.id),
        ]
    )
    await session.commit()
    state = _State()
    await state.update_data(hw_group=group.id)
    message = MagicMock(spec=Message)
    message.text = "12-mashq"
    message.answer = AsyncMock()
    bot = _bot()

    await handler.handle_homework(message, state, session, bot, user=teacher_user)  # type: ignore[arg-type]

    assert [call.args[0] for call in bot.send_message.await_args_list] == [-100500]  # the bot left -100600


async def test_homework_rejected_for_foreign_group(session: AsyncSession) -> None:
    _, teacher = await _teacher(session)
    group = await _group(session, teacher)
    stranger = await _user(session, 9)
    state = _State()
    await state.update_data(hw_group=group.id)
    message = MagicMock(spec=Message)
    message.text = "spam"
    message.answer = AsyncMock()
    bot = _bot()

    await handler.handle_homework(message, state, session, bot, user=stranger)  # type: ignore[arg-type]

    bot.send_message.assert_not_awaited()
    assert await ts.latest_homework(session, group.id) is None


async def test_attendance_toggle_and_save(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(handler, "today_tashkent", lambda: DAY)
    teacher_user, teacher = await _teacher(session)
    group = await _group(session, teacher)
    a, b = await _user(session, 2), await _user(session, 3)
    for student in (a, b):
        await ts.join_group(session, student, group.invite_code)
    state = _State()
    bot = _bot()

    await handler.cb_attendance(_callback(f"tch:att:{group.id}"), state, session, user=teacher_user)  # type: ignore[arg-type]
    await handler.cb_attendance_toggle(_callback(f"tch:at:{group.id}:{b.id}"), state, session, user=teacher_user)  # type: ignore[arg-type]
    await handler.cb_attendance_save(_callback(f"tch:ats:{group.id}"), state, session, bot, user=teacher_user)  # type: ignore[arg-type]

    stats = {s.user.id: s for s in await ts.member_stats(session, group, "2026-12")}
    assert (stats[a.id].present, stats[b.id].present, stats[b.id].lessons) == (1, 0, 1)
    assert [call.args[0] for call in bot.send_message.await_args_list] == [b.telegram_id]  # only the absent one


async def test_join_command_notifies_teacher(session: AsyncSession) -> None:
    teacher_user, teacher = await _teacher(session)
    group = await _group(session, teacher)
    student = await _user(session, 2)
    message = MagicMock(spec=Message)
    message.answer = AsyncMock()
    command = MagicMock(args=group.invite_code)
    bot = _bot()

    await handler.handle_join(message, command, session, bot, user=student)

    assert bot.send_message.await_args is not None
    assert bot.send_message.await_args.args[0] == teacher_user.telegram_id
    assert [g.id for g, _ in await ts.student_groups(session, student)] == [group.id]

"""Universitet (F12.8): applications, groups, student joins, timetable parsing, lesson attendance."""

import html
import re
import secrets
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.university import (
    UNI_ACTIVE,
    UNI_PENDING,
    UNI_REJECTED,
    UniAttendance,
    UniGroup,
    UniLesson,
    UniStudent,
    University,
)
from app.db.models.user import User

MAX_GROUPS = 300
MAX_LESSONS_PER_GROUP = 60

WEEKDAYS = ("Dushanba", "Seshanba", "Chorshanba", "Payshanba", "Juma", "Shanba", "Yakshanba")
# Longest prefixes first so "cho" wins over "ch"; Russian short names too.
_WEEKDAY_PREFIXES: tuple[tuple[str, int], ...] = (
    ("du", 0), ("se", 1), ("cho", 2), ("ch", 2), ("pa", 3), ("ju", 4), ("sh", 5), ("ya", 6),
    ("пн", 0), ("пон", 0), ("вт", 1), ("ср", 2), ("чт", 3), ("чет", 3), ("пт", 4), ("пят", 4),
    ("сб", 5), ("суб", 5), ("вс", 6), ("вос", 6),
)  # fmt: skip
_LINE_RE = re.compile(r"^\s*(?P<day>[^\W\d_]+)\.?\s+(?P<h>\d{1,2})[:.](?P<m>\d{2})\s+(?P<rest>.+?)\s*$")

STATUS_LABELS = {UNI_PENDING: "⏳ Moderatsiyada", UNI_ACTIVE: "✅ Ulangan", UNI_REJECTED: "❌ Rad etilgan"}


@dataclass(frozen=True)
class LessonDraft:
    weekday: int
    start_time: str
    subject: str
    room: str | None


@dataclass(frozen=True)
class StudentAttendance:
    student: UniStudent
    present: int
    lessons: int


def _new_code() -> str:
    return secrets.token_hex(4).upper()


def month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


# ---------------------------------------------------------------- timetable parsing


def parse_weekday(word: str) -> int | None:
    word = word.lower()
    for prefix, day in _WEEKDAY_PREFIXES:
        if word.startswith(prefix):
            return day
    return None


def parse_schedule(text: str) -> tuple[list[LessonDraft], list[str]]:
    """Parse lines like ``Du 09:00 Fuqarolik huquqi, 204-xona``. Returns lessons and per-line errors."""
    lessons: list[LessonDraft] = []
    errors: list[str] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip():
            continue
        match = _LINE_RE.match(raw)
        weekday = parse_weekday(match.group("day")) if match else None
        if match is None or weekday is None:
            errors.append(f"{number}-qator: kun va vaqt topilmadi")
            continue
        hour, minute = int(match.group("h")), int(match.group("m"))
        if hour > 23 or minute > 59:
            errors.append(f"{number}-qator: vaqt noto'g'ri")
            continue
        subject, _, room = match.group("rest").partition(",")
        subject = " ".join(subject.split())[:120]
        if not subject:
            errors.append(f"{number}-qator: fan nomi yo'q")
            continue
        lessons.append(LessonDraft(weekday, f"{hour:02d}:{minute:02d}", subject, " ".join(room.split())[:40] or None))
    lessons.sort(key=lambda lesson: (lesson.weekday, lesson.start_time))
    return lessons, errors


# ---------------------------------------------------------------- universities


async def get_by_coordinator(session: AsyncSession, user_id: int) -> University | None:
    stmt = select(University).where(University.coordinator_user_id == user_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def apply(session: AsyncSession, user: User, name: str, city: str, position: str) -> University:
    """Create or update the coordinator's university application; it goes (back) to moderation."""
    university = await get_by_coordinator(session, user.id)
    if university is None:
        university = University(coordinator_user_id=user.id, name=name, city=city, coordinator_position=position)
        session.add(university)
    else:
        university.name, university.city, university.coordinator_position = name, city, position
        university.status = UNI_PENDING
        university.reject_reason = None
    await session.commit()
    await session.refresh(university)
    return university


async def moderate(
    session: AsyncSession, university_id: int, approve: bool, reason: str | None = None
) -> University | None:
    university = await session.get(University, university_id)
    if university is None or university.status != UNI_PENDING:
        return None
    university.status = UNI_ACTIVE if approve else UNI_REJECTED
    university.reject_reason = None if approve else reason
    await session.commit()
    return university


async def active_universities(session: AsyncSession) -> list[University]:
    stmt = select(University).where(University.status == UNI_ACTIVE).order_by(University.name)
    return list((await session.execute(stmt)).scalars().all())


# ---------------------------------------------------------------- groups and students


async def create_group(session: AsyncSession, university: University, name: str) -> UniGroup | None:
    if university.status != UNI_ACTIVE:
        return None
    count = (await session.execute(select(func.count(UniGroup.id)).where(UniGroup.university_id == university.id))).scalar_one()
    if int(count) >= MAX_GROUPS:
        return None
    group = UniGroup(university_id=university.id, name=name, invite_code=_new_code())
    session.add(group)
    await session.commit()
    await session.refresh(group)
    return group


async def groups_of(session: AsyncSession, university_id: int) -> list[UniGroup]:
    stmt = select(UniGroup).where(UniGroup.university_id == university_id).order_by(UniGroup.name)
    return list((await session.execute(stmt)).scalars().all())


async def own_group(session: AsyncSession, user: User, group_id: int) -> UniGroup | None:
    """The group if ``user`` coordinates its (active) university."""
    group = await session.get(UniGroup, group_id)
    if group is None:
        return None
    university = await session.get(University, group.university_id)
    if university is None or university.coordinator_user_id != user.id or university.status != UNI_ACTIVE:
        return None
    return group


async def join(session: AsyncSession, user: User, code: str, full_name: str) -> tuple[str, UniGroup | None]:
    """Codes: ok, not_found, already (already in a group of that university)."""
    stmt = select(UniGroup).where(UniGroup.invite_code == code.strip().upper())
    group = (await session.execute(stmt)).scalar_one_or_none()
    university = await session.get(University, group.university_id) if group else None
    if group is None or university is None or university.status != UNI_ACTIVE:
        return "not_found", None
    same_uni = (
        select(UniStudent.id)
        .join(UniGroup, UniGroup.id == UniStudent.group_id)
        .where(UniStudent.user_id == user.id, UniGroup.university_id == group.university_id)
    )
    if (await session.execute(same_uni)).first() is not None:
        return "already", group
    session.add(UniStudent(group_id=group.id, user_id=user.id, full_name=full_name))
    await session.commit()
    return "ok", group


async def group_students(session: AsyncSession, group_id: int) -> list[UniStudent]:
    stmt = select(UniStudent).where(UniStudent.group_id == group_id).order_by(UniStudent.full_name)
    return list((await session.execute(stmt)).scalars().all())


async def remove_student(session: AsyncSession, group: UniGroup, user_id: int) -> bool:
    stmt = select(UniStudent).where(UniStudent.group_id == group.id, UniStudent.user_id == user_id)
    student = (await session.execute(stmt)).scalar_one_or_none()
    if student is None:
        return False
    await session.delete(student)
    await session.commit()
    return True


async def memberships(session: AsyncSession, user: User) -> list[tuple[UniGroup, University]]:
    stmt = (
        select(UniGroup, University)
        .join(UniStudent, UniStudent.group_id == UniGroup.id)
        .join(University, University.id == UniGroup.university_id)
        .where(UniStudent.user_id == user.id, University.status == UNI_ACTIVE)
        .order_by(UniGroup.id)
    )
    return [(row[0], row[1]) for row in (await session.execute(stmt)).all()]


# ---------------------------------------------------------------- timetable and attendance


async def replace_schedule(session: AsyncSession, group: UniGroup, lessons: list[LessonDraft]) -> int:
    """Switch the group's old slots off and add the new ones. Returns how many were added."""
    for lesson in await lessons_of(session, group.id):
        lesson.is_active = False
    for draft in lessons[:MAX_LESSONS_PER_GROUP]:
        session.add(
            UniLesson(
                group_id=group.id,
                weekday=draft.weekday,
                start_time=draft.start_time,
                subject=draft.subject,
                room=draft.room,
            )
        )
    await session.commit()
    return min(len(lessons), MAX_LESSONS_PER_GROUP)


async def lessons_of(session: AsyncSession, group_id: int, weekday: int | None = None) -> list[UniLesson]:
    conditions = [UniLesson.group_id == group_id, UniLesson.is_active.is_(True)]
    if weekday is not None:
        conditions.append(UniLesson.weekday == weekday)
    stmt = select(UniLesson).where(*conditions).order_by(UniLesson.weekday, UniLesson.start_time)
    return list((await session.execute(stmt)).scalars().all())


async def own_lesson(session: AsyncSession, user: User, lesson_id: int) -> tuple[UniLesson, UniGroup] | None:
    lesson = await session.get(UniLesson, lesson_id)
    if lesson is None or not lesson.is_active:
        return None
    group = await own_group(session, user, lesson.group_id)
    return (lesson, group) if group is not None else None


async def save_attendance(
    session: AsyncSession, lesson: UniLesson, lesson_date: date, absent_ids: set[int]
) -> tuple[int, int]:
    """Everyone in the group present except ``absent_ids``; re-saving overwrites. Returns (present, absent)."""
    students = await group_students(session, lesson.group_id)
    stmt = select(UniAttendance).where(UniAttendance.lesson_id == lesson.id, UniAttendance.lesson_date == lesson_date)
    existing = {row.user_id: row for row in (await session.execute(stmt)).scalars().all()}
    present = 0
    for student in students:
        is_present = student.user_id not in absent_ids
        present += is_present
        row = existing.get(student.user_id)
        if row is None:
            session.add(
                UniAttendance(lesson_id=lesson.id, user_id=student.user_id, lesson_date=lesson_date, present=is_present)
            )
        else:
            row.present = is_present
    await session.commit()
    return present, len(students) - present


async def attendance_report(session: AsyncSession, group: UniGroup, month: str) -> list[StudentAttendance]:
    stmt = (
        select(UniAttendance)
        .join(UniLesson, UniLesson.id == UniAttendance.lesson_id)
        .where(UniLesson.group_id == group.id)
    )
    rows = [row for row in (await session.execute(stmt)).scalars().all() if month_key(row.lesson_date) == month]
    report = []
    for student in await group_students(session, group.id):
        mine = [row for row in rows if row.user_id == student.user_id]
        report.append(StudentAttendance(student, sum(row.present for row in mine), len(mine)))
    return report


# ---------------------------------------------------------------- formatting


def format_lessons(lessons: list[UniLesson], by_day: bool = True) -> str:
    if not lessons:
        return "Jadval hali kiritilmagan."
    lines: list[str] = []
    current: int | None = None
    for lesson in lessons:
        if by_day and lesson.weekday != current:
            current = lesson.weekday
            lines.append(f"\n<b>{WEEKDAYS[lesson.weekday]}</b>")
        room = f" · {html.escape(lesson.room)}" if lesson.room else ""
        lines.append(f"🕘 {lesson.start_time} — {html.escape(lesson.subject)}{room}")
    return "\n".join(lines).strip()


def format_university(university: University) -> str:
    lines = [
        f"🏛 <b>{html.escape(university.name)}</b>",
        f"📍 {html.escape(university.city)}",
        f"👤 Koordinator: {html.escape(university.coordinator_position)}",
        f"Holat: {STATUS_LABELS.get(university.status, university.status)}",
    ]
    if university.status == UNI_REJECTED and university.reject_reason:
        lines.append(f"Sabab: {html.escape(university.reject_reason)}")
    return "\n".join(lines)

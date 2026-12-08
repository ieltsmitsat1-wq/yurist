"""Ustoz (F12.7): teacher profiles and moderation, course requests, groups, attendance, homework, fees."""

import html
import secrets
from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.teacher import (
    PROFILE_ACTIVE,
    PROFILE_PENDING,
    PROFILE_REJECTED,
    REQUEST_ACCEPTED,
    REQUEST_DECLINED,
    REQUEST_PENDING,
    TeacherAttendance,
    TeacherCourseRequest,
    TeacherFeeRecord,
    TeacherGroup,
    TeacherGroupMember,
    TeacherHomework,
    TeacherProfile,
)
from app.db.models.user import User

MAX_GROUPS = 20
MAX_GROUP_MEMBERS = 60

SUBJECTS: tuple[str, ...] = (
    "Matematika", "Fizika", "Kimyo", "Biologiya", "Ona tili va adabiyot", "Rus tili",
    "Ingliz tili", "Tarix", "Geografiya", "Huquq", "Informatika", "Boshlang'ich ta'lim", "Boshqa",
)  # fmt: skip

STATUS_LABELS = {
    PROFILE_PENDING: "⏳ Moderatsiyada",
    PROFILE_ACTIVE: "✅ Faol",
    PROFILE_REJECTED: "❌ Rad etilgan",
}


@dataclass(frozen=True)
class ProfileDraft:
    full_name: str
    subject: str
    region: str
    experience: str
    bio: str
    price: str


@dataclass(frozen=True)
class MemberStats:
    user: User
    present: int
    lessons: int
    paid: bool


def month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def _new_code() -> str:
    return secrets.token_hex(4).upper()


# ---------------------------------------------------------------- profiles


async def get_profile(session: AsyncSession, user_id: int) -> TeacherProfile | None:
    stmt = select(TeacherProfile).where(TeacherProfile.user_id == user_id)
    return (await session.execute(stmt)).scalar_one_or_none()


async def save_profile(session: AsyncSession, user: User, draft: ProfileDraft) -> TeacherProfile:
    """Create or update the user's teacher profile; every change goes back to moderation."""
    profile = await get_profile(session, user.id)
    if profile is None:
        profile = TeacherProfile(user_id=user.id, **draft.__dict__)
        session.add(profile)
    else:
        for key, value in draft.__dict__.items():
            setattr(profile, key, value)
        profile.status = PROFILE_PENDING
        profile.reject_reason = None
    await session.commit()
    await session.refresh(profile)
    return profile


async def moderate_profile(
    session: AsyncSession, profile_id: int, approve: bool, reason: str | None = None
) -> TeacherProfile | None:
    profile = await session.get(TeacherProfile, profile_id)
    if profile is None or profile.status != PROFILE_PENDING:
        return None
    profile.status = PROFILE_ACTIVE if approve else PROFILE_REJECTED
    profile.reject_reason = None if approve else reason
    await session.commit()
    return profile


async def list_teachers(
    session: AsyncSession, subject: str | None, viewer_id: int, offset: int = 0
) -> tuple[TeacherProfile | None, int]:
    conditions = [TeacherProfile.status == PROFILE_ACTIVE, TeacherProfile.user_id != viewer_id]
    if subject:
        conditions.append(TeacherProfile.subject == subject)
    total = int((await session.execute(select(func.count(TeacherProfile.id)).where(*conditions))).scalar_one())
    if offset >= total:
        return None, total
    stmt = select(TeacherProfile).where(*conditions).order_by(TeacherProfile.id.desc()).offset(offset).limit(1)
    return (await session.execute(stmt)).scalar_one_or_none(), total


async def student_count(session: AsyncSession, teacher_id: int) -> int:
    stmt = (
        select(func.count(func.distinct(TeacherGroupMember.student_user_id)))
        .join(TeacherGroup, TeacherGroup.id == TeacherGroupMember.group_id)
        .where(TeacherGroup.teacher_id == teacher_id)
    )
    return int((await session.execute(stmt)).scalar_one())


# ---------------------------------------------------------------- course requests


async def request_course(
    session: AsyncSession, student: User, teacher_id: int, message: str
) -> tuple[str, TeacherCourseRequest | None]:
    """Codes: ok, not_found, own, exists (already pending or accepted)."""
    teacher = await session.get(TeacherProfile, teacher_id)
    if teacher is None or teacher.status != PROFILE_ACTIVE:
        return "not_found", None
    if teacher.user_id == student.id:
        return "own", None
    stmt = select(TeacherCourseRequest).where(
        TeacherCourseRequest.teacher_id == teacher_id, TeacherCourseRequest.student_user_id == student.id
    )
    existing = (await session.execute(stmt)).scalar_one_or_none()
    if existing is not None and existing.status != REQUEST_DECLINED:
        return "exists", existing
    if existing is None:
        existing = TeacherCourseRequest(teacher_id=teacher_id, student_user_id=student.id, message=message)
        session.add(existing)
    else:  # a declined student may ask again
        existing.status = REQUEST_PENDING
        existing.message = message
    await session.commit()
    await session.refresh(existing)
    return "ok", existing


async def answer_request(
    session: AsyncSession, teacher_user: User, request_id: int, accept: bool
) -> TeacherCourseRequest | None:
    request = await session.get(TeacherCourseRequest, request_id)
    if request is None or request.status != REQUEST_PENDING:
        return None
    teacher = await session.get(TeacherProfile, request.teacher_id)
    if teacher is None or teacher.user_id != teacher_user.id:
        return None
    request.status = REQUEST_ACCEPTED if accept else REQUEST_DECLINED
    await session.commit()
    return request


async def pending_requests(session: AsyncSession, teacher_id: int) -> list[tuple[TeacherCourseRequest, User]]:
    stmt = (
        select(TeacherCourseRequest, User)
        .join(User, User.id == TeacherCourseRequest.student_user_id)
        .where(TeacherCourseRequest.teacher_id == teacher_id, TeacherCourseRequest.status == REQUEST_PENDING)
        .order_by(TeacherCourseRequest.id)
        .limit(20)
    )
    return [(row[0], row[1]) for row in (await session.execute(stmt)).all()]


# ---------------------------------------------------------------- groups


async def create_group(
    session: AsyncSession, teacher: TeacherProfile, name: str, schedule: str, monthly_fee: int
) -> TeacherGroup | None:
    """None when the teacher is not active or already has MAX_GROUPS active groups."""
    if teacher.status != PROFILE_ACTIVE:
        return None
    count_stmt = select(func.count(TeacherGroup.id)).where(
        TeacherGroup.teacher_id == teacher.id, TeacherGroup.is_active.is_(True)
    )
    if int((await session.execute(count_stmt)).scalar_one()) >= MAX_GROUPS:
        return None
    group = TeacherGroup(
        teacher_id=teacher.id, name=name, schedule=schedule, monthly_fee=max(monthly_fee, 0), invite_code=_new_code()
    )
    session.add(group)
    await session.commit()
    await session.refresh(group)
    return group


async def teacher_groups(session: AsyncSession, teacher_id: int) -> list[TeacherGroup]:
    stmt = (
        select(TeacherGroup)
        .where(TeacherGroup.teacher_id == teacher_id, TeacherGroup.is_active.is_(True))
        .order_by(TeacherGroup.id)
    )
    return list((await session.execute(stmt)).scalars().all())


async def own_group(session: AsyncSession, user: User, group_id: int) -> TeacherGroup | None:
    """The group if ``user`` is its teacher."""
    group = await session.get(TeacherGroup, group_id)
    if group is None or not group.is_active:
        return None
    teacher = await session.get(TeacherProfile, group.teacher_id)
    return group if teacher is not None and teacher.user_id == user.id else None


async def join_group(session: AsyncSession, student: User, code: str) -> tuple[str, TeacherGroup | None]:
    """Codes: ok, not_found, own, already, full."""
    stmt = select(TeacherGroup).where(
        TeacherGroup.invite_code == code.strip().upper(), TeacherGroup.is_active.is_(True)
    )
    group = (await session.execute(stmt)).scalar_one_or_none()
    if group is None:
        return "not_found", None
    teacher = await session.get(TeacherProfile, group.teacher_id)
    if teacher is not None and teacher.user_id == student.id:
        return "own", group
    members = await group_members(session, group.id)
    if any(member.id == student.id for member in members):
        return "already", group
    if len(members) >= MAX_GROUP_MEMBERS:
        return "full", group
    session.add(TeacherGroupMember(group_id=group.id, student_user_id=student.id))
    await session.commit()
    return "ok", group


async def leave_group(session: AsyncSession, student: User, group_id: int) -> bool:
    stmt = select(TeacherGroupMember).where(
        TeacherGroupMember.group_id == group_id, TeacherGroupMember.student_user_id == student.id
    )
    member = (await session.execute(stmt)).scalar_one_or_none()
    if member is None:
        return False
    await session.delete(member)
    await session.commit()
    return True


async def remove_member(session: AsyncSession, group: TeacherGroup, student_user_id: int) -> bool:
    stmt = select(TeacherGroupMember).where(
        TeacherGroupMember.group_id == group.id, TeacherGroupMember.student_user_id == student_user_id
    )
    member = (await session.execute(stmt)).scalar_one_or_none()
    if member is None:
        return False
    await session.delete(member)
    await session.commit()
    return True


async def group_members(session: AsyncSession, group_id: int) -> list[User]:
    stmt = (
        select(User)
        .join(TeacherGroupMember, TeacherGroupMember.student_user_id == User.id)
        .where(TeacherGroupMember.group_id == group_id)
        .order_by(User.full_name, User.id)
    )
    return list((await session.execute(stmt)).scalars().all())


async def student_groups(session: AsyncSession, student: User) -> list[tuple[TeacherGroup, TeacherProfile]]:
    stmt = (
        select(TeacherGroup, TeacherProfile)
        .join(TeacherGroupMember, TeacherGroupMember.group_id == TeacherGroup.id)
        .join(TeacherProfile, TeacherProfile.id == TeacherGroup.teacher_id)
        .where(TeacherGroupMember.student_user_id == student.id, TeacherGroup.is_active.is_(True))
        .order_by(TeacherGroup.id)
    )
    return [(row[0], row[1]) for row in (await session.execute(stmt)).all()]


# ---------------------------------------------------------------- attendance, homework, fees


async def save_attendance(
    session: AsyncSession, group: TeacherGroup, lesson_date: date, absent_ids: set[int]
) -> tuple[int, int]:
    """Mark every member present except ``absent_ids`` (re-saving a day overwrites it). Returns (present, absent)."""
    members = await group_members(session, group.id)
    existing_stmt = select(TeacherAttendance).where(
        TeacherAttendance.group_id == group.id, TeacherAttendance.lesson_date == lesson_date
    )
    existing = {row.student_user_id: row for row in (await session.execute(existing_stmt)).scalars().all()}
    present = 0
    for member in members:
        is_present = member.id not in absent_ids
        present += is_present
        row = existing.get(member.id)
        if row is None:
            session.add(
                TeacherAttendance(
                    group_id=group.id, student_user_id=member.id, lesson_date=lesson_date, present=is_present
                )
            )
        else:
            row.present = is_present
    await session.commit()
    return present, len(members) - present


async def add_homework(session: AsyncSession, group: TeacherGroup, text: str) -> TeacherHomework:
    homework = TeacherHomework(group_id=group.id, text=text)
    session.add(homework)
    await session.commit()
    await session.refresh(homework)
    return homework


async def latest_homework(session: AsyncSession, group_id: int) -> TeacherHomework | None:
    stmt = (
        select(TeacherHomework).where(TeacherHomework.group_id == group_id).order_by(TeacherHomework.id.desc()).limit(1)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def toggle_fee(session: AsyncSession, group: TeacherGroup, student_user_id: int, month: str) -> bool | None:
    """Mark a member's month paid / unpaid. Returns the new state, or None if not a member."""
    if not any(member.id == student_user_id for member in await group_members(session, group.id)):
        return None
    stmt = select(TeacherFeeRecord).where(
        TeacherFeeRecord.group_id == group.id,
        TeacherFeeRecord.student_user_id == student_user_id,
        TeacherFeeRecord.month == month,
    )
    record = (await session.execute(stmt)).scalar_one_or_none()
    if record is not None:
        await session.delete(record)
        await session.commit()
        return False
    session.add(
        TeacherFeeRecord(group_id=group.id, student_user_id=student_user_id, month=month, amount=group.monthly_fee)
    )
    await session.commit()
    return True


async def member_stats(session: AsyncSession, group: TeacherGroup, month: str) -> list[MemberStats]:
    """Per member: lessons attended / held this month and whether the month is paid."""
    members = await group_members(session, group.id)
    att_stmt = select(TeacherAttendance).where(TeacherAttendance.group_id == group.id)
    attendance = [
        row for row in (await session.execute(att_stmt)).scalars().all() if month_key(row.lesson_date) == month
    ]
    paid_stmt = select(TeacherFeeRecord.student_user_id).where(
        TeacherFeeRecord.group_id == group.id, TeacherFeeRecord.month == month
    )
    paid = set((await session.execute(paid_stmt)).scalars().all())
    stats = []
    for member in members:
        rows = [row for row in attendance if row.student_user_id == member.id]
        stats.append(MemberStats(member, sum(row.present for row in rows), len(rows), member.id in paid))
    return stats


# ---------------------------------------------------------------- formatting


def money(amount: int) -> str:
    return f"{amount:,}".replace(",", " ") + " so'm"


def format_profile(profile: TeacherProfile, students: int | None = None, with_status: bool = False) -> str:
    lines = [
        f"👨‍🏫 <b>{html.escape(profile.full_name)}</b>",
        f"📘 Fan: {html.escape(profile.subject)}",
        f"📍 Hudud: {html.escape(profile.region)}",
        f"🎓 Tajriba: {html.escape(profile.experience)}",
        f"💵 Narx: {html.escape(profile.price)}",
    ]
    if students:
        lines.append(f"👥 Platformadagi o'quvchilari: {students}")
    lines += ["", html.escape(profile.bio)]
    if with_status:
        lines += ["", f"Holat: {STATUS_LABELS.get(profile.status, profile.status)}"]
        if profile.status == PROFILE_REJECTED and profile.reject_reason:
            lines.append(f"Sabab: {html.escape(profile.reject_reason)}")
    return "\n".join(lines)


def format_group(group: TeacherGroup, members: int) -> str:
    fee = money(group.monthly_fee) if group.monthly_fee else "bepul"
    return (
        f"👥 <b>{html.escape(group.name)}</b>\n"
        f"🗓 Jadval: {html.escape(group.schedule)}\n"
        f"💳 Oylik to'lov: {fee}\n"
        f"🙋 O'quvchilar: {members}/{MAX_GROUP_MEMBERS}\n"
        f"🔑 Qo'shilish: <code>/guruh {group.invite_code}</code>"
    )


def user_link(user: User) -> str:
    name = html.escape(user.full_name or "Foydalanuvchi")
    return f'<a href="tg://user?id={user.telegram_id}">{name}</a>'

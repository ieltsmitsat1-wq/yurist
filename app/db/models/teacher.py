"""Ustoz (F12.7): teacher profiles, course requests, groups, attendance, homework and fee records.

Fee records only note who has paid a teacher for a month; no money moves through the platform.
"""

from datetime import date
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin

PROFILE_PENDING = "pending"
PROFILE_ACTIVE = "active"
PROFILE_REJECTED = "rejected"

REQUEST_PENDING = "pending"
REQUEST_ACCEPTED = "accepted"
REQUEST_DECLINED = "declined"


class TeacherProfile(Base, TimestampMixin):
    __tablename__ = "tch_profiles"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("status", PROFILE_PENDING)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    subject: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    region: Mapped[str] = mapped_column(String(60), nullable=False)
    experience: Mapped[str] = mapped_column(String(120), nullable=False)
    bio: Mapped[str] = mapped_column(Text, nullable=False)
    price: Mapped[str] = mapped_column(String(60), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=PROFILE_PENDING, nullable=False, index=True)
    reject_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)


class TeacherCourseRequest(Base, TimestampMixin):
    __tablename__ = "tch_course_requests"
    __table_args__ = (UniqueConstraint("teacher_id", "student_user_id", name="uq_tch_request_teacher_student"),)

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("status", REQUEST_PENDING)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    teacher_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tch_profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=REQUEST_PENDING, nullable=False)


class TeacherGroup(Base, TimestampMixin):
    __tablename__ = "tch_groups"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("is_active", True)
        kw.setdefault("monthly_fee", 0)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    teacher_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tch_profiles.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    schedule: Mapped[str] = mapped_column(String(120), nullable=False)
    monthly_fee: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)  # whole so'm, 0 = free
    invite_code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class TeacherGroupMember(Base, TimestampMixin):
    __tablename__ = "tch_group_members"
    __table_args__ = (UniqueConstraint("group_id", "student_user_id", name="uq_tch_member_group_student"),)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tch_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )


class TeacherAttendance(Base, TimestampMixin):
    __tablename__ = "tch_attendance"
    __table_args__ = (
        UniqueConstraint("group_id", "student_user_id", "lesson_date", name="uq_tch_attendance_lesson"),
    )

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tch_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    lesson_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    present: Mapped[bool] = mapped_column(Boolean, nullable=False)


class TeacherHomework(Base, TimestampMixin):
    __tablename__ = "tch_homework"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tch_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    text: Mapped[str] = mapped_column(Text, nullable=False)


class TeacherFeeRecord(Base, TimestampMixin):
    __tablename__ = "tch_fee_records"
    __table_args__ = (
        UniqueConstraint("group_id", "student_user_id", "month", name="uq_tch_fee_group_student_month"),
    )

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tch_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    student_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    month: Mapped[str] = mapped_column(String(7), nullable=False)  # "YYYY-MM"
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)  # whole so'm

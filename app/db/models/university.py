"""Universitet (F12.8): connected universities, student groups, weekly schedule and lesson attendance."""

from datetime import date
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin

UNI_PENDING = "pending"
UNI_ACTIVE = "active"
UNI_REJECTED = "rejected"


class University(Base, TimestampMixin):
    __tablename__ = "uni_universities"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("status", UNI_PENDING)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    # The coordinator who applied; one university per coordinator.
    coordinator_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    city: Mapped[str] = mapped_column(String(60), nullable=False)
    coordinator_position: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=UNI_PENDING, nullable=False, index=True)
    reject_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)


class UniGroup(Base, TimestampMixin):
    __tablename__ = "uni_groups"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    university_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("uni_universities.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    invite_code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False, index=True)


class UniStudent(Base, TimestampMixin):
    __tablename__ = "uni_students"
    __table_args__ = (UniqueConstraint("group_id", "user_id", name="uq_uni_student_group_user"),)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("uni_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)  # as written in the university register


class UniLesson(Base, TimestampMixin):
    """One weekly slot of a group's timetable."""

    __tablename__ = "uni_lessons"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    group_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("uni_groups.id", ondelete="CASCADE"), nullable=False, index=True
    )
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)  # 0 = Monday
    start_time: Mapped[str] = mapped_column(String(5), nullable=False)  # "HH:MM"
    subject: Mapped[str] = mapped_column(String(120), nullable=False)
    room: Mapped[str | None] = mapped_column(String(40), nullable=True)
    # A new timetable switches old slots off instead of deleting them, so attendance history stays.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("is_active", True)
        super().__init__(**kw)


class UniAttendance(Base, TimestampMixin):
    __tablename__ = "uni_attendance"
    __table_args__ = (
        UniqueConstraint("lesson_id", "user_id", "lesson_date", name="uq_uni_attendance_lesson_user_date"),
    )

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    lesson_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("uni_lessons.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    lesson_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    present: Mapped[bool] = mapped_column(Boolean, nullable=False)

"""Staff management (F11): companies, employees, tasks and geofenced attendance."""

from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin

ROLE_MANAGER = "manager"
ROLE_EMPLOYEE = "employee"

TASK_PENDING = "pending"
TASK_ACCEPTED = "accepted"
TASK_REJECTED = "rejected"
TASK_DONE = "done"
TASK_CANCELLED = "cancelled"
TASK_OPEN_STATUSES: tuple[str, ...] = (TASK_PENDING, TASK_ACCEPTED)


class HrCompany(Base, TimestampMixin):
    __tablename__ = "hr_companies"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("work_start", time(9, 0))
        kw.setdefault("late_grace_minutes", 10)
        kw.setdefault("office_radius_m", 150)
        kw.setdefault("daily_report", True)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    owner_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    invite_code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False, index=True)
    work_start: Mapped[time] = mapped_column(Time, nullable=False)  # Tashkent local time
    late_grace_minutes: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    office_lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    office_lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    office_radius_m: Mapped[int] = mapped_column(Integer, default=150, nullable=False)
    daily_report: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_report_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class HrEmployee(Base, TimestampMixin):
    __tablename__ = "hr_employees"
    __table_args__ = (UniqueConstraint("company_id", "user_id", name="uq_hr_employee_company_user"),)

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("role", ROLE_EMPLOYEE)
        kw.setdefault("is_active", True)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("hr_companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    display_name: Mapped[str] = mapped_column(String(100), nullable=False)
    role: Mapped[str] = mapped_column(String(20), default=ROLE_EMPLOYEE, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class HrTask(Base, TimestampMixin):
    __tablename__ = "hr_tasks"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("status", TASK_PENDING)
        kw.setdefault("reminded", False)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("hr_companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    creator_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    assignee_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default=TASK_PENDING, nullable=False)
    reminded: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class HrAttendance(Base, TimestampMixin):
    __tablename__ = "hr_attendance"
    __table_args__ = (UniqueConstraint("company_id", "user_id", "work_date", name="uq_hr_attendance_day"),)

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("is_late", False)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    company_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("hr_companies.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    work_date: Mapped[date] = mapped_column(Date, nullable=False)
    checked_in_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    checked_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_late: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    distance_m: Mapped[int] = mapped_column(Integer, nullable=False)

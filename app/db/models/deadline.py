"""Lawyer deadlines (court hearings, filing dates) with staged reminders."""

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin


class LawyerDeadline(Base, TimestampMixin):
    """A deadline owned by a lawyer; reminders go out 3 days, 1 day and on the day."""

    __tablename__ = "lawyer_deadlines"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("reminded_3d", False)
        kw.setdefault("reminded_1d", False)
        kw.setdefault("reminded_day", False)
        kw.setdefault("is_done", False)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    owner_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    reminded_3d: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reminded_1d: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reminded_day: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_done: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

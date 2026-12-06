"""CRM extension models: lead profiles, activity notes and follow-up tasks.

These tables are additive: they reference existing users/system_access rows
and never alter the existing schema.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import BigInteger, DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin


class CrmLeadProfile(Base, TimestampMixin):
    """Extra CRM attributes attached one-to-one to a user/lead."""

    __tablename__ = "crm_lead_profiles"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("priority", "normal")
        kw.setdefault("tags", "")
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    company: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source: Mapped[str | None] = mapped_column(String(100), nullable=True)
    tags: Mapped[str] = mapped_column(Text, default="", nullable=False)  # comma separated
    deal_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    priority: Mapped[str] = mapped_column(String(20), default="normal", nullable=False)  # low, normal, high
    assigned_to_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("system_access.id", ondelete="SET NULL"), nullable=True, index=True
    )
    next_follow_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lost_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class CrmNote(Base, TimestampMixin):
    """Activity timeline entry for a lead (note, call, meeting, stage change...)."""

    __tablename__ = "crm_notes"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("note_type", "note")
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    note_type: Mapped[str] = mapped_column(
        String(30), default="note", nullable=False
    )  # note, call, meeting, email, stage_change, system
    text: Mapped[str] = mapped_column(Text, nullable=False)
    author: Mapped[str | None] = mapped_column(String(255), nullable=True)


class CrmMatter(Base, TimestampMixin):
    """A legal case (ish) handled for a client, with its next court/deadline date."""

    __tablename__ = "crm_matters"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("status", "open")
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    case_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    court: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False)  # open, closed
    next_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    next_date_label: Mapped[str | None] = mapped_column(String(255), nullable=True)  # e.g. "Sud majlisi"
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    assigned_to_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("system_access.id", ondelete="SET NULL"), nullable=True, index=True
    )


class CrmTask(Base, TimestampMixin):
    """Follow-up task / reminder, optionally linked to a lead."""

    __tablename__ = "crm_tasks"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("status", "open")
        kw.setdefault("priority", "normal")
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
    priority: Mapped[str] = mapped_column(String(20), default="normal", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="open", nullable=False)  # open, done
    assigned_to_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("system_access.id", ondelete="SET NULL"), nullable=True, index=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

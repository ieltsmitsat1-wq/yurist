"""Group mode (F17): Telegram groups the bot was added to, and their links to HR companies / teacher groups."""

from datetime import date
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin

LINK_HR = "hr"
LINK_TEACHER = "teacher"
LINK_KINDS: tuple[str, ...] = (LINK_HR, LINK_TEACHER)


class BotGroup(Base, TimestampMixin):
    """A group or supergroup the bot is (or was) a member of."""

    __tablename__ = "grp_chats"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("is_active", True)
        kw.setdefault("answers_enabled", True)
        kw.setdefault("answered_count", 0)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    added_by_telegram_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Group admins can switch AI answers off (/savollar_off) without removing the bot.
    answers_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Daily cap on AI answers per group (abuse protection, F2.6).
    answered_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    answered_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class BotGroupLink(Base, TimestampMixin):
    """A Telegram group linked to an HR company or a teacher's group (one link of each kind per chat)."""

    __tablename__ = "grp_links"
    __table_args__ = (UniqueConstraint("chat_id", "kind", name="uq_grp_link_chat_kind"),)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    ref_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    linked_by_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

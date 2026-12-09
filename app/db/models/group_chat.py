"""Group mode (F17): Telegram groups the bot was added to."""

from datetime import date
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin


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

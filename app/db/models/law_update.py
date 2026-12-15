"""Weekly Lex.uz law-news digest: settings, digests, deliveries and opt-outs.

All four tables are new (created by ``create_all``); no existing table changes.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin

DIGEST_SENDING = "sending"
DIGEST_SENT = "sent"
DIGEST_EMPTY = "empty"  # no new documents that week: nothing was sent

DELIVERY_SENT = "sent"
DELIVERY_BLOCKED = "blocked"  # user blocked the bot or deleted the account
DELIVERY_FAILED = "failed"


class LawDigestConfig(Base):
    """Admin switches for the weekly digest. One row; off until an admin turns it on."""

    __tablename__ = "law_digest_config"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("enabled", False)
        kw.setdefault("weekday", 0)
        kw.setdefault("hour", 11)
        kw.setdefault("minute", 0)
        kw.setdefault("max_items", 10)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Tashkent time: 0 = Monday ... 6 = Sunday
    weekday: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    hour: Mapped[int] = mapped_column(Integer, default=11, nullable=False)
    minute: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_items: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class LawDigest(Base, TimestampMixin):
    """One weekly digest in one language, with the exact text that was sent."""

    __tablename__ = "law_digests"
    __table_args__ = (UniqueConstraint("week_key", "language", name="uq_law_digest_week_lang"),)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    week_key: Mapped[str] = mapped_column(String(10), nullable=False)  # ISO week, e.g. "2026-W51"
    language: Mapped[str] = mapped_column(String(10), nullable=False)  # "uz" or "ru"
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    item_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=DIGEST_SENDING, nullable=False)
    sent_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    blocked_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    failed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LawDigestDelivery(Base, TimestampMixin):
    """Outcome of one digest for one user; makes a broadcast safe to resume after a restart."""

    __tablename__ = "law_digest_deliveries"
    __table_args__ = (UniqueConstraint("digest_id", "user_id", name="uq_law_digest_delivery"),)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    digest_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("law_digests.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False)


class LawUpdateOptOut(Base, TimestampMixin):
    """A user who turned the weekly digest off. No row means the user receives it."""

    __tablename__ = "law_update_optouts"

    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )

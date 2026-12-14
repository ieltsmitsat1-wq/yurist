"""Record of each user's answer to the terms of use (additive table, created by create_all)."""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base

CONSENT_ACCEPTED = "accepted"
CONSENT_DECLINED = "declined"
CONSENT_WITHDRAWN = "withdrawn"


class UserConsent(Base):
    """One row per answer: who, when, which terms version and what they chose.

    Rows are only ever added, never edited, so the history can be shown later as proof of
    consent. The newest row for a user decides whether the bot works for them.
    """

    __tablename__ = "user_consents"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    terms_version: Mapped[str] = mapped_column(String(20), nullable=False)
    action: Mapped[str] = mapped_column(String(20), nullable=False)
    language: Mapped[str] = mapped_column(String(10), nullable=False, default="uz")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

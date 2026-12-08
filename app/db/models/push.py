"""Push content models: per-user push settings, daily quiz questions, answers and deliveries."""

from datetime import date
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin

PUSH_KIND_DAILY_QUIZ = "daily_quiz"
PUSH_KIND_DID_YOU_KNOW = "did_you_know"
PUSH_KINDS: tuple[str, ...] = (PUSH_KIND_DAILY_QUIZ, PUSH_KIND_DID_YOU_KNOW)


class PushSetting(Base, TimestampMixin):
    """Which scheduled pushes a user receives. Missing row means everything is on."""

    __tablename__ = "push_settings"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("daily_quiz", True)
        kw.setdefault("did_you_know", True)
        kw.setdefault("is_blocked", False)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    daily_quiz: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    did_you_know: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Set when Telegram reports the user blocked the bot; no pushes are sent until they return.
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class DailyQuestion(Base, TimestampMixin):
    """Admin-authored multiple choice question grounded in a specific law article."""

    __tablename__ = "daily_questions"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("is_active", True)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    law_title: Mapped[str] = mapped_column(String(255), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    option_a: Mapped[str] = mapped_column(String(500), nullable=False)
    option_b: Mapped[str] = mapped_column(String(500), nullable=False)
    option_c: Mapped[str] = mapped_column(String(500), nullable=False)
    option_d: Mapped[str] = mapped_column(String(500), nullable=False)
    correct_option: Mapped[str] = mapped_column(String(1), nullable=False)  # "A".."D"
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(255), nullable=False)  # e.g. "Mehnat kodeksi, 145-modda"
    lex_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class DailyQuizAnswer(Base, TimestampMixin):
    """A user's single answer to a daily question (first answer counts)."""

    __tablename__ = "daily_quiz_answers"
    __table_args__ = (UniqueConstraint("user_id", "question_id", name="uq_quiz_answer_user_question"),)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("daily_questions.id", ondelete="CASCADE"), nullable=False
    )
    chosen_option: Mapped[str] = mapped_column(String(1), nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)


class PushDelivery(Base, TimestampMixin):
    """Record of one scheduled push sent to one user on one day (prevents double sends)."""

    __tablename__ = "push_deliveries"
    __table_args__ = (UniqueConstraint("user_id", "kind", "sent_on", name="uq_push_delivery_user_kind_day"),)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    item_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sent_on: Mapped[date] = mapped_column(Date, nullable=False)

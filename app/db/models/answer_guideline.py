"""Lawyer-written corrections that teach the bot how to answer (/sozlash)."""

from sqlalchemy import BigInteger, Boolean, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin


class AnswerGuideline(Base, TimestampMixin):
    __tablename__ = "answer_guidelines"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    # The test question and the bot answer the lawyer was not happy with (context for the AI).
    question: Mapped[str] = mapped_column(Text, default="", nullable=False)
    bot_answer: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # What the lawyer wants instead: a rule ("bunday deb javob ber") or a full model answer.
    instruction: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_telegram_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    created_by_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)

"""Legal test engine (TZ F12.2–F12.3): question bank, sessions, answers, profiles, reports."""

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin

QUIZ_OPTIONS: tuple[str, ...] = ("A", "B", "C", "D")

SESSION_ACTIVE = "active"
SESSION_FINISHED = "finished"
SESSION_STOPPED = "stopped"

REPORT_OPEN = "open"
REPORT_RESOLVED = "resolved"
REPORT_DISMISSED = "dismissed"
REPORT_STATUSES: tuple[str, ...] = (REPORT_OPEN, REPORT_RESOLVED, REPORT_DISMISSED)


class QuizQuestion(Base, TimestampMixin):
    """Admin-authored A–D question; every question cites its legal source."""

    __tablename__ = "quiz_questions"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("is_active", True)
        kw.setdefault("difficulty", 1)
        kw.setdefault("times_answered", 0)
        kw.setdefault("times_correct", 0)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    subject: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    topic: Mapped[str | None] = mapped_column(String(150), nullable=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    option_a: Mapped[str] = mapped_column(String(500), nullable=False)
    option_b: Mapped[str] = mapped_column(String(500), nullable=False)
    option_c: Mapped[str] = mapped_column(String(500), nullable=False)
    option_d: Mapped[str] = mapped_column(String(500), nullable=False)
    correct_option: Mapped[str] = mapped_column(String(1), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(255), nullable=False)
    lex_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    difficulty: Mapped[int] = mapped_column(Integer, default=1, nullable=False)  # 1..3
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    times_answered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    times_correct: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    def option_text(self, letter: str) -> str:
        return str(getattr(self, f"option_{letter.lower()}", ""))


class QuizSession(Base, TimestampMixin):
    """One run of N questions."""

    __tablename__ = "quiz_sessions"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("current_index", 0)
        kw.setdefault("correct_count", 0)
        kw.setdefault("points", 0)
        kw.setdefault("status", SESSION_ACTIVE)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subject: Mapped[str | None] = mapped_column(String(100), nullable=True)
    question_ids: Mapped[str] = mapped_column(Text, nullable=False)  # comma separated, in order
    current_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    correct_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    points: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=SESSION_ACTIVE, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def ids(self) -> list[int]:
        return [int(x) for x in self.question_ids.split(",") if x.strip().isdigit()]


class QuizAnswer(Base, TimestampMixin):
    __tablename__ = "quiz_answers"
    __table_args__ = (UniqueConstraint("session_id", "question_id", name="uq_quiz_session_question"),)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    session_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("quiz_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("quiz_questions.id", ondelete="CASCADE"), nullable=False
    )
    chosen_option: Mapped[str] = mapped_column(String(1), nullable=False)
    is_correct: Mapped[bool] = mapped_column(Boolean, nullable=False)


class QuizProfile(Base, TimestampMixin):
    """Per-user score, weekly score, streak, level and leaderboard nickname."""

    __tablename__ = "quiz_profiles"

    def __init__(self, **kw: Any) -> None:
        for key in ("total_points", "week_points", "week_answers", "streak", "best_streak"):
            kw.setdefault(key, 0)
        kw.setdefault("level", 1)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    nickname: Mapped[str | None] = mapped_column(String(20), unique=True, nullable=True)
    total_points: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    week_points: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    week_answers: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    week_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    streak: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # correct in a row
    best_streak: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    level: Mapped[int] = mapped_column(Integer, default=1, nullable=False)  # 1..3


DUEL_WAITING = "waiting"  # no opponent yet
DUEL_ACTIVE = "active"  # both joined, someone still playing
DUEL_FINISHED = "finished"


class QuizDuel(Base, TimestampMixin):
    """Asynchronous duel: both players answer the same questions, each in their own QuizSession."""

    __tablename__ = "quiz_duels"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("status", DUEL_WAITING)
        kw.setdefault("is_random", False)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(12), unique=True, nullable=False)
    challenger_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    opponent_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    is_random: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    subject: Mapped[str | None] = mapped_column(String(100), nullable=True)
    question_ids: Mapped[str] = mapped_column(Text, nullable=False)
    challenger_session_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("quiz_sessions.id", ondelete="CASCADE"), nullable=False
    )
    opponent_session_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("quiz_sessions.id", ondelete="CASCADE"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), default=DUEL_WAITING, nullable=False, index=True)
    winner_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)  # None + finished = draw
    joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


MOCK_ACTIVE = "active"
MOCK_FINISHED = "finished"


class QuizMock(Base, TimestampMixin):
    """Timed mock exam (F12.6): no feedback until the end, then answer sheet + estimated score."""

    __tablename__ = "quiz_mocks"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("status", MOCK_ACTIVE)
        kw.setdefault("current_index", 0)
        kw.setdefault("correct_count", 0)
        kw.setdefault("is_paid", False)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subject: Mapped[str | None] = mapped_column(String(100), nullable=True)
    question_ids: Mapped[str] = mapped_column(Text, nullable=False)
    is_paid: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)  # used a paid credit
    answers: Mapped[str] = mapped_column(Text, nullable=False)  # one char per question, "-" = blank
    current_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=MOCK_ACTIVE, nullable=False)
    correct_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)  # estimated 0..100
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def ids(self) -> list[int]:
        return [int(x) for x in self.question_ids.split(",") if x.strip().isdigit()]


class QuizQuestionReport(Base, TimestampMixin):
    """'Xato savol' complaint from a user, reviewed in the admin panel."""

    __tablename__ = "quiz_question_reports"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("status", REPORT_OPEN)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    question_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("quiz_questions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default=REPORT_OPEN, nullable=False, index=True)

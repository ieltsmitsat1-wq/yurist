"""Jobish (F8): resumes, vacancies, contact requests and complaints.

Phone numbers are never shown on a post: they open only when both sides agree (JobContactRequest).
"""

from typing import Any

from sqlalchemy import BigInteger, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin

KIND_RESUME = "resume"
KIND_VACANCY = "vacancy"
POST_KINDS: tuple[str, ...] = (KIND_RESUME, KIND_VACANCY)

POST_PENDING = "pending"  # waiting for moderation
POST_ACTIVE = "active"
POST_REJECTED = "rejected"
POST_CLOSED = "closed"  # closed by its owner
POST_STATUSES: tuple[str, ...] = (POST_PENDING, POST_ACTIVE, POST_REJECTED, POST_CLOSED)

CONTACT_PENDING = "pending"
CONTACT_ACCEPTED = "accepted"
CONTACT_DECLINED = "declined"


class JobPost(Base, TimestampMixin):
    __tablename__ = "job_posts"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("status", POST_PENDING)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    owner_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    field: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    region: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    salary: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default=POST_PENDING, nullable=False, index=True)
    reject_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    moderated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)


class JobContactRequest(Base, TimestampMixin):
    __tablename__ = "job_contact_requests"
    __table_args__ = (UniqueConstraint("post_id", "requester_user_id", name="uq_job_contact_post_requester"),)

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("status", CONTACT_PENDING)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    post_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("job_posts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    requester_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(20), default=CONTACT_PENDING, nullable=False)


class JobComplaint(Base, TimestampMixin):
    __tablename__ = "job_complaints"
    __table_args__ = (UniqueConstraint("post_id", "reporter_user_id", name="uq_job_complaint_post_reporter"),)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    post_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("job_posts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    reporter_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    reason: Mapped[str] = mapped_column(String(40), nullable=False)

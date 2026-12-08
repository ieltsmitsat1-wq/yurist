"""Client requests to the (single) lawyer — TZ F5."""

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import PK_BIGINT, Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.user import User

STATUS_NEW = "new"
STATUS_ACCEPTED = "accepted"
STATUS_CALLED = "called"
STATUS_REJECTED = "rejected"
STATUS_CLOSED = "closed"
STATUSES = (STATUS_NEW, STATUS_ACCEPTED, STATUS_CALLED, STATUS_REJECTED, STATUS_CLOSED)


class LawyerRequest(Base, TimestampMixin):
    __tablename__ = "lawyer_requests"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    region: Mapped[str] = mapped_column(String(100), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    contact_time: Mapped[str] = mapped_column(String(100), nullable=False)
    attachments: Mapped[str] = mapped_column(Text, default="", nullable=False)  # "kind:file_id" lines
    status: Mapped[str] = mapped_column(String(20), default=STATUS_NEW, nullable=False, index=True)
    status_changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    responded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )  # first move away from "new" — for response-time stats
    handled_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    lawyer_note: Mapped[str | None] = mapped_column(Text, nullable=True)  # internal, admin only

    user: Mapped["User"] = relationship("User")

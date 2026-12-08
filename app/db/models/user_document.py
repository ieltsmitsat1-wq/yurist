"""Files exchanged between a user and the bot ("Mening hujjatlarim")."""

from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import PK_BIGINT, Base, TimestampMixin

if TYPE_CHECKING:
    from app.db.models.user import User

# direction values
DIRECTION_SENT = "sent"  # the user uploaded it
DIRECTION_RECEIVED = "received"  # the bot generated it for the user


class UserDocument(Base, TimestampMixin):
    __tablename__ = "user_documents"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    direction: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(50), nullable=False)  # generated, audit_upload, fine
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    telegram_file_id: Mapped[str] = mapped_column(String(255), nullable=False)

    user: Mapped["User"] = relationship("User")

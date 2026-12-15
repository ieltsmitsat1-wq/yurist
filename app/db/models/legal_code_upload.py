"""PDF files of codes uploaded by the team in the admin panel (additive table, create_all)."""

from datetime import datetime

from sqlalchemy import DateTime, Integer, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, deferred, mapped_column

from app.db.base import PK_BIGINT, Base


class LegalCodeUpload(Base):
    """The team's own PDF for one code and edition; the bot sends it instead of building one.

    The file is kept here because the admin panel has no Telegram chat to upload it to; after
    the first send the bot reuses ``tg_file_id`` and does not read ``file_data`` again.
    """

    __tablename__ = "legal_code_uploads"
    __table_args__ = (UniqueConstraint("code_key", "variant", name="uq_legal_code_upload"),)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    code_key: Mapped[str] = mapped_column(String(16), nullable=False)
    variant: Mapped[str] = mapped_column(String(8), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    file_data: Mapped[bytes] = deferred(mapped_column(LargeBinary, nullable=False))
    tg_file_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

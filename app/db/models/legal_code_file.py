"""Telegram copies of the code files the bot has sent (additive table, created by create_all)."""

from datetime import datetime

from sqlalchemy import DateTime, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base


class LegalCodeFile(Base):
    """The last DOCX built for one code and edition, reused by its Telegram file_id.

    Only the file_id is kept, never the text: Telegram stores the file. A row older than
    ``legal_codes.FILE_TTL`` is rebuilt from Lex.uz on the next request.
    """

    __tablename__ = "legal_code_files"
    __table_args__ = (UniqueConstraint("code_key", "variant", name="uq_legal_code_file"),)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    code_key: Mapped[str] = mapped_column(String(16), nullable=False)
    variant: Mapped[str] = mapped_column(String(8), nullable=False)
    file_id: Mapped[str] = mapped_column(String(255), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False)
    built_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

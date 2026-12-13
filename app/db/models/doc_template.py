"""Free document templates the bot hands out as DOCX (additive table, created by create_all)."""

from typing import Any

from sqlalchemy import Boolean, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, deferred, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin


class DocTemplate(Base, TimestampMixin):
    """One template: a category, a title and the body text; Russian fields fall back to Uzbek."""

    __tablename__ = "doc_templates"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("is_active", True)
        kw.setdefault("order", 0)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    category_uz: Mapped[str] = mapped_column(String(100), nullable=False)
    category_ru: Mapped[str | None] = mapped_column(String(100), nullable=True)
    title_uz: Mapped[str] = mapped_column(String(255), nullable=False)
    title_ru: Mapped[str | None] = mapped_column(String(255), nullable=True)
    body_uz: Mapped[str] = mapped_column(Text, nullable=False)
    body_ru: Mapped[str | None] = mapped_column(Text, nullable=True)
    order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # The admin's original file, sent as-is instead of a DOCX rebuilt from the body text.
    file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_data: Mapped[bytes | None] = deferred(mapped_column(LargeBinary, nullable=True))

    def localized(self, lang: str) -> tuple[str, str, str]:
        """(category, title, body) in the user's language, Uzbek where Russian is missing."""
        if lang == "ru":
            return (
                self.category_ru or self.category_uz,
                self.title_ru or self.title_uz,
                self.body_ru or self.body_uz,
            )
        return self.category_uz, self.title_uz, self.body_uz

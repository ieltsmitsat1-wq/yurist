"""Admin switches for the bot's main-menu sections (additive table, created by create_all)."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class BotMenuSection(Base):
    """Whether a main-menu section is open to clients. Missing rows fall back to the code default."""

    __tablename__ = "bot_menu_sections"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

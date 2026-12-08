"""Investor and partner introductions (F7): one moderated card per user and one-way interests.

The platform only introduces people: no money passes through it.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin

ROLE_INVESTOR = "investor"
ROLE_PROJECT = "project"
ROLE_PARTNER = "partner"
INV_ROLES: tuple[str, ...] = (ROLE_INVESTOR, ROLE_PROJECT, ROLE_PARTNER)

CARD_PENDING = "pending"
CARD_ACTIVE = "active"
CARD_REJECTED = "rejected"
CARD_HIDDEN = "hidden"


class InvCard(Base, TimestampMixin):
    __tablename__ = "inv_cards"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("status", CARD_PENDING)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    owner_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    sectors: Mapped[str] = mapped_column(String(255), nullable=False)  # "; "-separated
    region: Mapped[str] = mapped_column(String(100), nullable=False)
    amount_range: Mapped[str] = mapped_column(String(20), nullable=False)
    about: Mapped[str] = mapped_column(Text, nullable=False)
    terms: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default=CARD_PENDING, nullable=False, index=True)
    reject_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    moderated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # When the owner accepted the rules (NDA, no money through the platform, no share sales).
    consent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class InvInterest(Base, TimestampMixin):
    """User ``from_user_id`` tapped "Menga qiziq" on ``card_id``. Two-way interest opens contacts."""

    __tablename__ = "inv_interests"
    __table_args__ = (UniqueConstraint("from_user_id", "card_id", name="uq_inv_interest_user_card"),)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    from_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    card_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("inv_cards.id", ondelete="CASCADE"), nullable=False, index=True
    )

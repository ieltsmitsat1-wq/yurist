"""Personal / family / business bookkeeping (F9): wallets, members and entries.

Separate from the payments ``transactions`` table: these are the user's own records, no money moves.
"""

from datetime import date
from typing import Any

from sqlalchemy import BigInteger, Boolean, Date, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import PK_BIGINT, Base, TimestampMixin

WALLET_PERSONAL = "personal"
WALLET_FAMILY = "family"
WALLET_BUSINESS = "business"
WALLET_KINDS: tuple[str, ...] = (WALLET_PERSONAL, WALLET_FAMILY, WALLET_BUSINESS)

ENTRY_EXPENSE = "expense"
ENTRY_INCOME = "income"
ENTRY_LENT = "lent"  # Qarz berdim
ENTRY_BORROWED = "borrowed"  # Qarz oldim
ENTRY_LENT_RETURNED = "lent_returned"  # Qarzimni qaytarishdi
ENTRY_BORROWED_REPAID = "borrowed_repaid"  # Qarzimni to'ladim
ENTRY_TYPES: tuple[str, ...] = (
    ENTRY_EXPENSE,
    ENTRY_INCOME,
    ENTRY_LENT,
    ENTRY_BORROWED,
    ENTRY_LENT_RETURNED,
    ENTRY_BORROWED_REPAID,
)


class FinanceWallet(Base, TimestampMixin):
    __tablename__ = "finance_wallets"

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("kind", WALLET_PERSONAL)
        kw.setdefault("daily_report", False)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    owner_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), default=WALLET_PERSONAL, nullable=False)
    # Code other people send with /qoshilish to join a family or business wallet.
    invite_code: Mapped[str] = mapped_column(String(16), unique=True, nullable=False, index=True)
    daily_report: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class FinanceWalletMember(Base, TimestampMixin):
    __tablename__ = "finance_wallet_members"
    __table_args__ = (UniqueConstraint("wallet_id", "user_id", name="uq_finance_member_wallet_user"),)

    def __init__(self, **kw: Any) -> None:
        kw.setdefault("is_current", False)
        super().__init__(**kw)

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    wallet_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("finance_wallets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # The wallet new entries go to; exactly one per user.
    is_current: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class FinanceEntry(Base, TimestampMixin):
    __tablename__ = "finance_entries"

    id: Mapped[int] = mapped_column(PK_BIGINT, primary_key=True, autoincrement=True)
    wallet_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("finance_wallets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    author_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    entry_type: Mapped[str] = mapped_column(String(20), nullable=False)
    amount: Mapped[int] = mapped_column(BigInteger, nullable=False)  # whole so'm
    category: Mapped[str] = mapped_column(String(30), nullable=False)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    entry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)

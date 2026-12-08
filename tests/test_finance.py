"""Tests for the Moliya section (F9): quick-entry parsing, wallets, reports, evening report."""

from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models.finance import (
    ENTRY_BORROWED,
    ENTRY_BORROWED_REPAID,
    ENTRY_EXPENSE,
    ENTRY_INCOME,
    ENTRY_LENT,
    ENTRY_LENT_RETURNED,
    WALLET_FAMILY,
)
from app.db.models.user import User
from app.services import finance_service as fs

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [t for name, t in Base.metadata.tables.items() if name != "legal_chunks"]
TODAY = date(2026, 12, 8)


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


async def _user(session: AsyncSession, tg: int) -> User:
    user = User(telegram_id=tg, full_name=f"U{tg}")
    session.add(user)
    await session.commit()
    return user


async def _add(session: AsyncSession, user: User, text: str, day: date = TODAY) -> None:
    parsed = fs.parse_quick_entry(text, today=day)
    assert parsed is not None, text
    await fs.add_entry(session, user, await fs.get_current_wallet(session, user), parsed)


# ---------------------------------------------------------------- parsing


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("taksiga 20 ming", 20_000),
        ("bozor 150000", 150_000),
        ("bozor 1 500 000 so'm", 1_500_000),
        ("oylik 5 mln", 5_000_000),
        ("oylik 1,5 mln", 1_500_000),
        ("dori 45k", 45_000),
    ],
)
def test_parse_amount(text: str, amount: int) -> None:
    parsed = fs.parse_quick_entry(text, today=TODAY)
    assert parsed is not None and parsed.amount == amount


@pytest.mark.parametrize(
    ("text", "entry_type", "category"),
    [
        ("taksiga 20 ming", ENTRY_EXPENSE, "transport"),
        ("uy ijarasi 3 mln", ENTRY_EXPENSE, "ijara"),
        ("svetga 120 ming", ENTRY_EXPENSE, "kommunal"),
        ("oylik tushdi 5 mln", ENTRY_INCOME, "ish_haqi"),
        ("Aliga qarz berdim 300 ming", ENTRY_LENT, "qarz"),
        ("akamdan qarz oldim 1 mln", ENTRY_BORROWED, "qarz"),
        ("Ali qarzni qaytardi 100 ming", ENTRY_LENT_RETURNED, "qarz"),
        ("qarzimni to‘ladim 200 ming", ENTRY_BORROWED_REPAID, "qarz"),
        ("nimadir 50 ming", ENTRY_EXPENSE, "boshqa"),
    ],
)
def test_parse_type_and_category(text: str, entry_type: str, category: str) -> None:
    parsed = fs.parse_quick_entry(text, today=TODAY)
    assert parsed is not None
    assert (parsed.entry_type, parsed.category) == (entry_type, category)


def test_parse_yesterday_and_note() -> None:
    parsed = fs.parse_quick_entry("Kecha non 8 ming", today=TODAY)
    assert parsed is not None
    assert parsed.entry_date == date(2026, 12, 7)
    assert parsed.note == "Kecha non 8 ming"


@pytest.mark.parametrize("text", ["salom", "0 so'm", "taksi"])
def test_parse_rejects_without_amount(text: str) -> None:
    assert fs.parse_quick_entry(text, today=TODAY) is None


def test_money_format() -> None:
    assert fs.money(1_500_000) == "1 500 000 so'm"


# ---------------------------------------------------------------- wallets and reports


@pytest.mark.asyncio
async def test_month_summary_and_debts(session: AsyncSession) -> None:
    user = await _user(session, 1)
    for text in ["oylik 5 mln", "taksiga 20 ming", "bozor 180 ming", "svetga 100 ming", "Aliga qarz berdim 300 ming"]:
        await _add(session, user, text)
    await _add(session, user, "Ali qarzni qaytardi 100 ming")
    await _add(session, user, "taksi 50 ming", day=date(2026, 11, 30))  # previous month

    wallet = await fs.get_current_wallet(session, user)
    start, end = fs.month_bounds(TODAY)
    summary = await fs.summarize(session, wallet.id, start, end)
    assert (summary.income, summary.expense, summary.count) == (5_000_000, 300_000, 4)
    assert summary.by_category[0] == ("oziq_ovqat", 180_000)
    text = fs.format_summary("Dekabr", summary)
    assert "Qoldiq: <b>+4 700 000 so'm</b>" in text and "(60%)" in text

    debts = await fs.debt_summary(session, wallet.id)
    assert (debts.owed_to_me, debts.i_owe) == (200_000, 0)
    assert len(debts.recent) == 2


@pytest.mark.asyncio
async def test_family_wallet_join_and_shared_entries(session: AsyncSession) -> None:
    owner, member, stranger = await _user(session, 1), await _user(session, 2), await _user(session, 3)
    family = await fs.create_wallet(session, owner, "Oila", WALLET_FAMILY)
    assert (await fs.get_current_wallet(session, owner)).id == family.id

    assert await fs.join_wallet(session, member, "nope") is None
    joined = await fs.join_wallet(session, member, family.invite_code.lower())
    assert joined is not None and joined.id == family.id
    await _add(session, member, "non 10 ming")
    await _add(session, owner, "go'sht 200 ming")

    start, end = fs.month_bounds(TODAY)
    assert (await fs.summarize(session, family.id, start, end)).expense == 210_000

    # Personal wallets cannot be joined; strangers cannot switch into someone else's wallet.
    personal = await fs.create_wallet(session, owner, "Men")
    assert await fs.join_wallet(session, stranger, personal.invite_code) is None
    assert await fs.switch_wallet(session, stranger, family.id) is None
    assert [w.name for w, _ in await fs.list_wallets(session, member)] == ["Oila"]


@pytest.mark.asyncio
async def test_entry_edit_permissions(session: AsyncSession) -> None:
    owner, member = await _user(session, 1), await _user(session, 2)
    family = await fs.create_wallet(session, owner, "Oila", WALLET_FAMILY)
    await fs.join_wallet(session, member, family.invite_code)
    parsed = fs.parse_quick_entry("non 10 ming", today=TODAY)
    assert parsed is not None
    owner_entry = await fs.add_entry(session, owner, family, parsed)

    assert await fs.set_entry_category(session, member, owner_entry.id, "uy") is None  # not author, not owner
    assert await fs.set_entry_category(session, owner, owner_entry.id, "bogus") is None
    updated = await fs.set_entry_category(session, owner, owner_entry.id, "uy")
    assert updated is not None and updated.category == "uy"
    assert await fs.delete_entry(session, member, owner_entry.id) is False
    assert await fs.delete_entry(session, owner, owner_entry.id) is True


@pytest.mark.asyncio
async def test_evening_report_only_for_enabled_wallets_with_entries(session: AsyncSession) -> None:
    owner, member = await _user(session, 11), await _user(session, 12)
    family = await fs.create_wallet(session, owner, "Oila", WALLET_FAMILY)
    await fs.join_wallet(session, member, family.invite_code)
    assert await fs.toggle_daily_report(session, member, family.id) is None  # only the owner
    assert await fs.toggle_daily_report(session, owner, family.id) is True

    sent: list[tuple[int, str]] = []

    async def send(chat_id: int, text: str) -> None:
        sent.append((chat_id, text))

    now = datetime(2026, 12, 8, 16, 0, tzinfo=UTC)  # 21:00 Tashkent
    assert await fs.send_evening_reports(session, send, now=now) == 0  # empty day: nothing sent

    await _add(session, member, "non 10 ming")
    assert await fs.send_evening_reports(session, send, now=now) == 2
    assert sorted(chat for chat, _ in sent) == [11, 12]
    assert "08.12.2026 yakuni" in sent[0][1]

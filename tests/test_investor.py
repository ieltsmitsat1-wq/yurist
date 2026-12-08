"""Tests for Investor va hamkor (F7): validation, moderation, feed visibility, mutual-interest contacts."""

from collections.abc import AsyncGenerator

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models.investor import (
    CARD_ACTIVE,
    CARD_HIDDEN,
    CARD_PENDING,
    CARD_REJECTED,
    ROLE_INVESTOR,
    ROLE_PARTNER,
    ROLE_PROJECT,
    InvCard,
)
from app.db.models.user import User
from app.services import investor_service as inv

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [t for name, t in Base.metadata.tables.items() if name != "legal_chunks"]
ABOUT = "Samarqandda kichik non sexi, 3 yillik tajriba, kengaytirish rejasi bor."


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


def _draft(role: str, about: str = ABOUT, terms: str | None = None) -> inv.CardDraft:
    return inv.CardDraft(
        role=role,
        sectors=[inv.SECTORS[0]],
        region=inv.REGIONS[0],
        amount_range="5_20k",
        about=about,
        terms=terms,
    )


async def _user(session: AsyncSession, tg: int) -> User:
    user = User(telegram_id=tg, full_name=f"U{tg}", phone_number=f"+99890000{tg:04d}")
    session.add(user)
    await session.commit()
    return user


async def _active_card(session: AsyncSession, user: User, role: str) -> InvCard:
    card = await inv.save_card(session, user, _draft(role))
    assert isinstance(card, InvCard)
    await inv.moderate(session, card, True, "mod")
    return card


# ---------------------------------------------------------------- validation


@pytest.mark.parametrize(
    "text",
    ["Kompaniya aksiyalarini taklif qilaman", "ulushimni sotaman 20%", "Yillik dividend 30%", "Продаю долю в бизнесе"],
)
def test_share_sale_detected(text: str) -> None:
    assert inv.offers_share_sale(text)


def test_share_sale_not_triggered_by_profit_share() -> None:
    assert not inv.offers_share_sale("Foydadan ulush 30%, muddat 2 yil")


def test_validate_draft() -> None:
    assert inv.validate_draft(_draft(ROLE_PROJECT)) is None
    assert inv.validate_draft(_draft("boss")) == "invalid"
    assert inv.validate_draft(_draft(ROLE_PROJECT, about="qisqa")) == "short"
    assert inv.validate_draft(_draft(ROLE_PROJECT, terms="aksiya sotaman")) == "share_sale"
    too_many = _draft(ROLE_PROJECT)
    too_many.sectors = list(inv.SECTORS[:4])
    assert inv.validate_draft(too_many) == "invalid"


# ---------------------------------------------------------------- cards


@pytest.mark.asyncio
async def test_save_card_resets_moderation_on_update(session: AsyncSession) -> None:
    user = await _user(session, 1)
    card = await _active_card(session, user, ROLE_PROJECT)
    assert card.status == CARD_ACTIVE
    updated = await inv.save_card(session, user, _draft(ROLE_PROJECT, about=ABOUT + " Yangilandi."))
    assert isinstance(updated, InvCard) and updated.id == card.id and updated.status == CARD_PENDING
    await inv.moderate(session, updated, False, "mod", "Ma'lumot to'liq emas")
    assert updated.status == CARD_REJECTED and updated.reject_reason == "Ma'lumot to'liq emas"


@pytest.mark.asyncio
async def test_feed_shows_only_active_opposite_roles(session: AsyncSession) -> None:
    investor = await _user(session, 1)
    project = await _user(session, 2)
    partner = await _user(session, 3)
    other_investor = await _user(session, 4)
    pending_project = await _user(session, 5)
    await _active_card(session, investor, ROLE_INVESTOR)
    project_card = await _active_card(session, project, ROLE_PROJECT)
    partner_card = await _active_card(session, partner, ROLE_PARTNER)
    await _active_card(session, other_investor, ROLE_INVESTOR)
    await inv.save_card(session, pending_project, _draft(ROLE_PROJECT))  # not moderated yet

    seen = set()
    card, total = await inv.feed(session, investor, 0)
    assert total == 2
    for offset in range(total):
        card, _ = await inv.feed(session, investor, offset)
        assert card is not None
        seen.add(card.id)
    assert seen == {project_card.id, partner_card.id}

    _, partner_total = await inv.feed(session, partner, 0)
    assert partner_total == 3  # partners see investors and projects (and other partners)

    assert await inv.set_hidden(session, project, hidden=True) is not None
    _, total_after_hide = await inv.feed(session, investor, 0)
    assert total_after_hide == 1
    card_after = await inv.get_my_card(session, project)
    assert card_after is not None and card_after.status == CARD_HIDDEN


# ---------------------------------------------------------------- interests


@pytest.mark.asyncio
async def test_mutual_interest_opens_contacts(session: AsyncSession) -> None:
    investor = await _user(session, 1)
    project = await _user(session, 2)
    no_card = await _user(session, 3)
    investor_card = await _active_card(session, investor, ROLE_INVESTOR)
    project_card = await _active_card(session, project, ROLE_PROJECT)

    assert (await inv.add_interest(session, no_card, project_card.id)).status == "no_card"
    assert (await inv.add_interest(session, investor, investor_card.id)).status == "self"
    assert (await inv.add_interest(session, investor, project_card.id)).status == "new"
    assert (await inv.add_interest(session, investor, project_card.id)).status == "duplicate"
    assert await inv.mutual_matches(session, investor) == []
    assert await inv.incoming_interest_count(session, project) == 1

    assert (await inv.add_interest(session, project, investor_card.id)).status == "mutual"
    matches = await inv.mutual_matches(session, investor)
    assert [(c.id, u.id) for c, u in matches] == [(project_card.id, project.id)]
    assert await inv.open_contacts_count(session, project_card) == 1
    assert "+998900000002" in inv.contact_line(project)


@pytest.mark.asyncio
async def test_interest_in_inactive_card(session: AsyncSession) -> None:
    investor = await _user(session, 1)
    project = await _user(session, 2)
    await _active_card(session, investor, ROLE_INVESTOR)
    pending = await inv.save_card(session, project, _draft(ROLE_PROJECT))
    assert isinstance(pending, InvCard)
    assert (await inv.add_interest(session, investor, pending.id)).status == "inactive"


def test_format_card_escapes_and_shows_terms() -> None:
    card = InvCard(
        id=7, owner_user_id=1, role=ROLE_PROJECT, sectors="Savdo", region="Andijon", amount_range="lt5k",
        about="<b>do'kon</b> ochmoqchiman", terms="Foydadan 30%", status=CARD_ACTIVE,
    )  # fmt: skip
    text = inv.format_card(card, contacts_open=2, with_status=True)
    assert "&lt;b&gt;do&#x27;kon&lt;/b&gt;" in text
    assert "Shartlari:</b> Foydadan 30%" in text and "Kontakt ochilgan: 2" in text

"""Investor and partner introductions (F7): cards, moderation, feed and mutual-interest contact reveal."""

import html
import re
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.investor import (
    CARD_ACTIVE,
    CARD_HIDDEN,
    CARD_PENDING,
    CARD_REJECTED,
    INV_ROLES,
    ROLE_INVESTOR,
    ROLE_PARTNER,
    ROLE_PROJECT,
    InvCard,
    InvInterest,
)
from app.db.models.user import User
from app.services.job_service import FIELDS as SECTORS
from app.services.job_service import REGIONS

__all__ = ["REGIONS", "SECTORS"]

MAX_SECTORS = 3
ABOUT_MAX = 800
TERMS_MAX = 400

ROLE_LABELS: dict[str, str] = {
    ROLE_INVESTOR: "💼 Investor",
    ROLE_PROJECT: "💡 Loyiha egasi",
    ROLE_PARTNER: "🤝 Hamkor",
}
AMOUNT_LABELS: dict[str, str] = {
    "lt5k": "5 ming $ gacha",
    "5_20k": "5–20 ming $",
    "20_100k": "20–100 ming $",
    "gt100k": "100 ming $ dan yuqori",
    "none": "Mablag' emas (tajriba, mehnat, aloqalar)",
}
STATUS_LABELS: dict[str, str] = {
    CARD_PENDING: "⏳ Moderatsiyada",
    CARD_ACTIVE: "✅ Faol",
    CARD_REJECTED: "❌ Rad etilgan",
    CARD_HIDDEN: "🙈 Yashirilgan",
}

# Who sees whose cards: investors look for projects, project owners for investors; partners see both.
_FEED_ROLES: dict[str, tuple[str, ...]] = {
    ROLE_INVESTOR: (ROLE_PROJECT, ROLE_PARTNER),
    ROLE_PROJECT: (ROLE_INVESTOR, ROLE_PARTNER),
    ROLE_PARTNER: INV_ROLES,
}

# Share / stock offers are not accepted (F7.1); such cards are refused before moderation.
_SHARE_SALE_RE = re.compile(r"\b(aksiya\w*|ulush\w*\s+sot\w*|ulush\w*ni\s+sot\w*|dividend\w*|акци\w*|дол\w+\s+прода\w*|прода\w*\s+дол\w*)", re.IGNORECASE)


@dataclass
class CardDraft:
    role: str
    sectors: list[str]
    region: str
    amount_range: str
    about: str
    terms: str | None


def offers_share_sale(text: str) -> bool:
    return bool(_SHARE_SALE_RE.search(text))


def validate_draft(draft: CardDraft) -> str | None:
    """Error code for an invalid draft, or None."""
    if draft.role not in INV_ROLES or draft.amount_range not in AMOUNT_LABELS or draft.region not in REGIONS:
        return "invalid"
    if not draft.sectors or len(draft.sectors) > MAX_SECTORS or any(s not in SECTORS for s in draft.sectors):
        return "invalid"
    if len(draft.about.strip()) < 20:
        return "short"
    if offers_share_sale(f"{draft.about} {draft.terms or ''}"):
        return "share_sale"
    return None


async def get_my_card(session: AsyncSession, user: User) -> InvCard | None:
    res = await session.execute(select(InvCard).where(InvCard.owner_user_id == user.id))
    return res.scalar_one_or_none()


async def save_card(session: AsyncSession, user: User, draft: CardDraft, now: datetime | None = None) -> InvCard | str:
    """Create or replace the user's card; it goes (back) to moderation. Returns an error code on failure."""
    error = validate_draft(draft)
    if error:
        return error
    card = await get_my_card(session, user)
    if card is None:
        card = InvCard(owner_user_id=user.id, consent_at=now or datetime.now(UTC))
        session.add(card)
    card.role = draft.role
    card.sectors = "; ".join(draft.sectors)
    card.region = draft.region
    card.amount_range = draft.amount_range
    card.about = draft.about.strip()[:ABOUT_MAX]
    card.terms = (draft.terms or "").strip()[:TERMS_MAX] or None
    card.status = CARD_PENDING
    card.reject_reason = None
    card.moderated_by = None
    await session.commit()
    await session.refresh(card)
    return card


async def moderate(session: AsyncSession, card: InvCard, approve: bool, moderator: str, reason: str | None = None) -> None:
    card.status = CARD_ACTIVE if approve else CARD_REJECTED
    card.reject_reason = None if approve else reason
    card.moderated_by = moderator[:255]
    await session.commit()


async def set_hidden(session: AsyncSession, user: User, hidden: bool) -> InvCard | None:
    """Owner hides an active card from the feed or shows a hidden one again."""
    card = await get_my_card(session, user)
    if card is None:
        return None
    if hidden and card.status == CARD_ACTIVE:
        card.status = CARD_HIDDEN
    elif not hidden and card.status == CARD_HIDDEN:
        card.status = CARD_ACTIVE
    else:
        return None
    await session.commit()
    return card


async def feed(session: AsyncSession, user: User, offset: int) -> tuple[InvCard | None, int]:
    """The card at ``offset`` among active cards this user should see, and the total count."""
    mine = await get_my_card(session, user)
    roles = _FEED_ROLES[mine.role] if mine is not None else INV_ROLES
    condition = (InvCard.status == CARD_ACTIVE, InvCard.owner_user_id != user.id, InvCard.role.in_(roles))
    total = (await session.execute(select(func.count(InvCard.id)).where(*condition))).scalar() or 0
    if total == 0:
        return None, 0
    offset %= total
    res = await session.execute(select(InvCard).where(*condition).order_by(InvCard.id.desc()).offset(offset).limit(1))
    return res.scalar_one_or_none(), total


@dataclass(frozen=True)
class InterestResult:
    status: str  # new | duplicate | mutual | self | inactive | no_card
    card: InvCard | None = None


async def add_interest(session: AsyncSession, user: User, card_id: int) -> InterestResult:
    """Record "Menga qiziq". Mutual when the card owner already showed interest in this user's card."""
    card = await session.get(InvCard, card_id)
    if card is None or card.status != CARD_ACTIVE:
        return InterestResult("inactive")
    if card.owner_user_id == user.id:
        return InterestResult("self", card)
    mine = await get_my_card(session, user)
    if mine is None or mine.status != CARD_ACTIVE:
        return InterestResult("no_card", card)
    existing = await session.execute(
        select(InvInterest.id).where(InvInterest.from_user_id == user.id, InvInterest.card_id == card.id)
    )
    if existing.scalar_one_or_none() is not None:
        return InterestResult("duplicate", card)
    session.add(InvInterest(from_user_id=user.id, card_id=card.id))
    await session.commit()
    back = await session.execute(
        select(InvInterest.id).where(InvInterest.from_user_id == card.owner_user_id, InvInterest.card_id == mine.id)
    )
    return InterestResult("mutual" if back.scalar_one_or_none() is not None else "new", card)


async def mutual_matches(session: AsyncSession, user: User) -> list[tuple[InvCard, User]]:
    """Cards (with owners) where interest goes both ways: their contacts are open to this user."""
    mine = await get_my_card(session, user)
    if mine is None:
        return []
    liked_by_me = select(InvInterest.card_id).where(InvInterest.from_user_id == user.id)
    liked_me = select(InvInterest.from_user_id).where(InvInterest.card_id == mine.id)
    res = await session.execute(
        select(InvCard, User)
        .join(User, User.id == InvCard.owner_user_id)
        .where(InvCard.id.in_(liked_by_me), InvCard.owner_user_id.in_(liked_me))
        .order_by(InvCard.id.desc())
    )
    return [(row[0], row[1]) for row in res.all()]


async def open_contacts_count(session: AsyncSession, card: InvCard) -> int:
    """How many people have exchanged contacts with this card's owner."""
    owner = await session.get(User, card.owner_user_id)
    return len(await mutual_matches(session, owner)) if owner is not None else 0


async def incoming_interest_count(session: AsyncSession, user: User) -> int:
    mine = await get_my_card(session, user)
    if mine is None:
        return 0
    res = await session.execute(select(func.count(InvInterest.id)).where(InvInterest.card_id == mine.id))
    return int(res.scalar() or 0)


def format_card(card: InvCard, owner: User | None = None, contacts_open: int | None = None, with_status: bool = False) -> str:
    esc = html.escape
    lines = [f"<b>{ROLE_LABELS[card.role]}</b> · №{card.id}"]
    if with_status:
        lines.append(STATUS_LABELS[card.status] + (f": {esc(card.reject_reason)}" if card.reject_reason else ""))
    lines += [
        f"📍 Hudud: {esc(card.region)}",
        f"💰 Mablag': {AMOUNT_LABELS[card.amount_range]}",
        f"🏷 Sohalar: {esc(card.sectors)}",
        "",
        f"<b>O'zi haqida:</b> {esc(card.about)}",
    ]
    if card.terms:
        lines.append(f"<b>Shartlari:</b> {esc(card.terms)}")
    if owner is not None:
        lines.append("")
        if owner.phone_number:
            lines.append("✅ Telefon Telegram orqali tasdiqlangan")
        if owner.created_at is not None:
            created = owner.created_at if owner.created_at.tzinfo else owner.created_at.replace(tzinfo=UTC)
            lines.append(f"Platformada: {max(0, (datetime.now(UTC) - created).days)} kun")
    if contacts_open is not None:
        lines.append(f"Kontakt ochilgan: {contacts_open}")
    return "\n".join(lines)


def contact_line(user: User) -> str:
    name = html.escape(user.full_name or "Foydalanuvchi")
    phone = html.escape(user.phone_number or "—")
    return f'<a href="tg://user?id={user.telegram_id}">{name}</a>, tel: {phone}'


"""Client profile data the bot remembers so it does not ask twice (currently the region)."""

from collections.abc import Sequence

from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.user import User

_AMBIGUOUS_FIRST_WORDS = {"toshkent", "ташкент", "ташкентская", "г.", "boshqa", "другая"}


def _norm(text: str) -> str:
    return text.casefold().replace("ʻ", "'").replace("ʼ", "'").replace("`", "'").replace("‘", "'").strip()


def match_region(saved: str | None, options: Sequence[str]) -> int | None:
    """Index of the option meaning the saved region: an exact match, else a unique first-word match
    ("Samarqand" ~ "Samarqand viloyati"). Toshkent city and region differ only after the first word
    and have different prices, so they match exactly or not at all.
    """
    if not saved or not saved.strip():
        return None
    key = _norm(saved)
    for i, option in enumerate(options):
        if _norm(option) == key:
            return i
    first = key.split()[0]
    if first in _AMBIGUOUS_FIRST_WORDS:
        return None
    hits = [i for i, option in enumerate(options) if option.strip() and _norm(option).split()[0] == first]
    return hits[0] if len(hits) == 1 else None


async def remember_region(session: AsyncSession, user: User | None, region: str) -> None:
    """Save the region the client just picked."""
    if user is None or not region.strip() or user.region == region:
        return
    user.region = region[:100]
    await session.commit()

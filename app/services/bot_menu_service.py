"""Load and change which bot main-menu sections are open to clients."""

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import menu_sections
from app.db.models.bot_menu import BotMenuSection
from app.services.access_service import AccessService

logger = logging.getLogger(__name__)


class BotMenuService:
    """Admin switches for menu sections, plus the bot's in-process snapshot of them."""

    @classmethod
    async def get_states(cls, session: AsyncSession) -> dict[str, bool]:
        """Every section's switch: the stored value, or the code default when none is stored."""
        rows = (await session.execute(select(BotMenuSection))).scalars().all()
        stored = {row.key: row.enabled for row in rows}
        return {s.key: stored.get(s.key, s.default_enabled) for s in menu_sections.SECTIONS}

    @classmethod
    async def set_states(cls, session: AsyncSession, changes: dict[str, bool]) -> dict[str, bool]:
        """Store the given switches and refresh the snapshot. Unknown keys raise ValueError."""
        unknown = set(changes) - set(menu_sections.SECTIONS_BY_KEY)
        if unknown:
            raise ValueError(f"Noma'lum bo'lim: {', '.join(sorted(unknown))}")
        for key, enabled in changes.items():
            row = await session.get(BotMenuSection, key)
            if row is None:
                session.add(BotMenuSection(key=key, enabled=enabled))
            else:
                row.enabled = enabled
        await session.commit()
        logger.info("Bot menu sections changed: %s", changes)
        return await cls.refresh_snapshot(session)

    @classmethod
    async def refresh_snapshot(cls, session: AsyncSession) -> dict[str, bool]:
        """Reload switches and team IDs into the process snapshot the bot reads."""
        states = await cls.get_states(session)
        team_ids = await AccessService.get_active_lawyer_ids(session)
        team_ids |= await AccessService.get_active_admin_ids(session)
        menu_sections.apply_snapshot(states, team_ids)
        return states

    @classmethod
    async def ensure_fresh(cls, session: AsyncSession) -> None:
        """Reload the snapshot when it is missing or older than its TTL; keep the old one on errors."""
        if not menu_sections.snapshot_is_stale():
            return
        try:
            await cls.refresh_snapshot(session)
        except Exception as exc:  # noqa: BLE001
            await session.rollback()
            logger.warning("Could not refresh bot menu snapshot: %s", exc)

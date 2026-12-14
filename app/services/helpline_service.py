"""Service for managing public helplines and categories."""

import logging

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.helpline import Helpline
from app.services.helpline_catalog import CATEGORY_ORDER, DEFAULT_HELPLINES, LEGACY_DEFAULTS
from app.services.helpline_catalog_history import PREVIOUS_CATALOG_ROWS, CatalogRow

__all__ = ["DEFAULT_HELPLINES", "HelplineService", "split_phone_numbers"]

logger = logging.getLogger(__name__)


def split_phone_numbers(phone_number: str) -> list[str]:
    """Split a stored value such as "1007 / +998 71 232-10-07" into separate numbers."""
    return [part.strip() for part in phone_number.split("/") if part.strip()]


def _category_rank(category: tuple[str, str]) -> tuple[int, str]:
    """Known categories keep the catalog order; ones the admin added follow alphabetically."""
    for index, (cat_uz, _cat_ru) in enumerate(CATEGORY_ORDER):
        if category[0] == cat_uz:
            return index, ""
    return len(CATEGORY_ORDER), category[0]


_CURRENT_CATEGORIES = {cat_uz for cat_uz, _cat_ru in CATEGORY_ORDER}


def _catalog_row(item: object) -> CatalogRow:
    """All seeded fields of a row (a Helpline or a catalog dict) as one comparable tuple."""
    def get(key: str) -> object:
        return item[key] if isinstance(item, dict) else getattr(item, key)

    return (
        str(get("category_uz")),
        str(get("category_ru")),
        str(get("organization_uz")),
        str(get("organization_ru")),
        str(get("phone_number")),
        str(get("description_uz") or ""),
        str(get("description_ru") or ""),
        int(str(get("order") or 0)),
    )


_CURRENT_ROWS = frozenset(_catalog_row(item) for item in DEFAULT_HELPLINES)


def _is_old_default(row: Helpline) -> bool:
    """A row seeded by an earlier version and never edited since.

    Very old rows are matched by name and number in a category the bot no longer uses; rows
    from a recent catalog are matched field by field, and stay when the current catalog
    still has them unchanged.
    """
    if (
        row.category_uz not in _CURRENT_CATEGORIES
        and (row.organization_uz, row.phone_number) in LEGACY_DEFAULTS
    ):
        return True
    if not row.is_active:
        return False
    fields = _catalog_row(row)
    return fields in PREVIOUS_CATALOG_ROWS and fields not in _CURRENT_ROWS


class HelplineService:
    """Service to handle database operations for helplines."""

    @classmethod
    async def get_all(cls, session: AsyncSession) -> list[Helpline]:
        """Fetch all helplines sorted by category and order."""
        stmt = select(Helpline).order_by(Helpline.order.asc(), Helpline.id.desc())
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @classmethod
    async def get_active_categories(cls, session: AsyncSession) -> list[tuple[str, str]]:
        """Get distinct active categories (category_uz, category_ru)."""
        stmt = (
            select(Helpline.category_uz, Helpline.category_ru)
            .where(Helpline.is_active.is_(True))
            .distinct()
        )
        res = await session.execute(stmt)
        categories = [(str(row[0]), str(row[1])) for row in res.all()]
        return sorted(categories, key=_category_rank)

    @classmethod
    async def get_by_category(
        cls, session: AsyncSession, category_name: str
    ) -> list[Helpline]:
        """Get all active helplines for given category (matched by uz or ru)."""
        stmt = (
            select(Helpline)
            .where(
                Helpline.is_active.is_(True),
                (Helpline.category_uz == category_name) | (Helpline.category_ru == category_name),
            )
            .order_by(Helpline.order.asc(), Helpline.id.asc())
        )
        res = await session.execute(stmt)
        return list(res.scalars().all())

    @classmethod
    async def seed_default_helplines(cls, session: AsyncSession) -> None:
        """Seed default helplines if table is empty."""
        count_stmt = select(func.count(Helpline.id))
        count_res = await session.execute(count_stmt)
        count = count_res.scalar() or 0

        if count == 0:
            logger.info("Helplines table is empty. Seeding default public helplines...")
            for item in DEFAULT_HELPLINES:
                helpline = Helpline(**item)
                session.add(helpline)
            await session.commit()
            logger.info("Successfully seeded %d default helplines.", len(DEFAULT_HELPLINES))

    @classmethod
    async def refresh_unedited_defaults(cls, session: AsyncSession) -> int:
        """Replace the catalog seeded by earlier versions with the checked one.

        Runs only while the table still holds an untouched row from an older catalog, so it acts
        once per catalog change. Rows the admin added
        or edited stay as they are, and a checked number the admin already has is not added
        again. Returns the number of rows added.
        """
        rows = list((await session.execute(select(Helpline))).scalars())
        legacy = [r for r in rows if _is_old_default(r)]
        if not legacy:
            return 0

        legacy_ids = {r.id for r in legacy}
        for row in legacy:
            await session.delete(row)
        kept = {(r.organization_uz, r.phone_number) for r in rows if r.id not in legacy_ids}
        added = 0
        for item in DEFAULT_HELPLINES:
            if (item["organization_uz"], item["phone_number"]) in kept:
                continue
            session.add(Helpline(**item))
            added += 1
        await session.commit()
        logger.info(
            "Replaced %d old default helplines with %d checked ones.", len(legacy), added
        )
        return added

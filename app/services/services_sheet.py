"""Services catalog read from a public Google Sheet (CSV export) and mirrored into ``services``.

Sheet columns (first row is the header, extra columns ignored):
``Hizmat nomi``, ``Hizmat narxi``, ``Qiyin holat uchun narx``, ``Viloyat``.
The same service may repeat with a different price per region.

Each sheet row becomes one ``Service`` (service_type ``sheet``) titled "<name> — <region>", so
the existing payment flow (``buy_service:<id>``, P2P, Stars) works unchanged. Every other
service is switched off: the sheet is the whole catalog. Changes show up within
``CACHE_TTL_SECONDS``.
"""

import csv
import io
import logging
import re
import time
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.service import Service
from app.services.courts_sheet import _download, unique

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 600
SHEET_SERVICE_TYPE = "sheet"
_TITLE_MAX = 255

# Accept both spellings the team uses ("Hizmat" / "Xizmat").
_NAME_KEYS = ("hizmat nomi", "xizmat nomi")
_PRICE_KEYS = ("hizmat narxi", "xizmat narxi")
_HARD_PRICE_KEYS = ("qiyin holat uchun narx",)
_REGION_KEYS = ("viloyat",)


@dataclass(frozen=True)
class SheetService:
    name: str
    price: str
    hard_price: str = ""
    region: str = ""

    @property
    def title(self) -> str:
        title = f"{self.name} — {self.region}" if self.region else self.name
        return title[:_TITLE_MAX]

    @property
    def description(self) -> str | None:
        return f"Qiyin holat uchun narx: {self.hard_price}" if self.hard_price else None


def _pick(row: dict[str, str], keys: tuple[str, ...]) -> str:
    return next((row[k] for k in keys if row.get(k)), "")


def _clean_name(name: str) -> str:
    """Collapse stray spaces so "berish( davlat" and "berish(davlat" group as one service."""
    return re.sub(r"\(\s+", "(", re.sub(r"\s+", " ", name)).strip()


def parse_csv(text: str) -> list[SheetService]:
    """Rows without a name or price are skipped; a repeated name + region keeps the first row."""
    rows: dict[str, SheetService] = {}
    for raw in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        clean = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items()}
        item = SheetService(
            name=_clean_name(_pick(clean, _NAME_KEYS)),
            price=_pick(clean, _PRICE_KEYS),
            hard_price=_pick(clean, _HARD_PRICE_KEYS),
            region=_pick(clean, _REGION_KEYS),
        )
        if item.name and item.price:
            rows.setdefault(item.title, item)
    return list(rows.values())


_cache: tuple[float, list[SheetService]] | None = None
_synced_at: float | None = None


async def load_rows() -> list[SheetService]:
    """Cached sheet rows; on a fetch error the last good copy is kept. Never raises."""
    global _cache
    if not settings.SERVICES_SHEET_ID:
        return []
    now = time.monotonic()
    if _cache is not None and now - _cache[0] < CACHE_TTL_SECONDS:
        return _cache[1]
    try:
        rows = parse_csv(await _download(settings.SERVICES_SHEET_ID, settings.SERVICES_SHEET_GID))
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not load services sheet: %s", e)
        return _cache[1] if _cache is not None else []
    _cache = (now, rows)
    return rows


def invalidate_cache() -> None:
    global _cache, _synced_at
    _cache = None
    _synced_at = None


async def sync_catalog(session: AsyncSession) -> list[SheetService]:
    """Mirror the sheet into ``services`` once per cache refresh; returns the sheet rows.

    With no sheet configured, or an empty/unreadable sheet, the catalog is left as it is.
    """
    global _synced_at
    rows = await load_rows()
    if not rows or _cache is None or _synced_at == _cache[0]:
        return rows

    existing = (await session.execute(select(Service))).scalars().all()
    by_title = {s.title_uz: s for s in existing if s.service_type == SHEET_SERVICE_TYPE}
    for service in existing:
        if by_title.get(service.title_uz) is not service:
            service.is_active = False  # not from the sheet: soft-off, old transactions still point at it
    titles = {r.title for r in rows}
    for title, service in by_title.items():
        if title not in titles:
            service.is_active = False
    for row in rows:
        item = by_title.get(row.title)
        if item is None:
            item = Service(title_uz=row.title, title_ru=row.title, price=row.price, service_type=SHEET_SERVICE_TYPE)
            session.add(item)
        item.title_ru = row.title  # the sheet has no Russian names
        item.price = row.price
        item.description_uz = row.description
        item.description_ru = f"Цена для сложного случая: {row.hard_price}" if row.hard_price else None
        item.is_active = True
    await session.commit()
    _synced_at = _cache[0]
    logger.info("Services sheet synced: %d rows", len(rows))
    return rows


def groups(rows: list[SheetService]) -> list[str]:
    """Distinct service names in sheet order."""
    return unique([r.name for r in rows])


def group_rows(rows: list[SheetService], name: str) -> list[SheetService]:
    return [r for r in rows if r.name == name]

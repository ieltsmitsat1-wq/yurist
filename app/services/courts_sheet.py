"""Court directory for the "⚖️ Sudlar" section, read from a public Google Sheet (CSV export).

Sheet columns (first row is the header): turi, viloyat, nomi, manzil, telefon, email, jadval_url, lat, lon.
Lawyers edit the sheet; the bot picks up changes within ``CACHE_TTL_SECONDS``.
"""

import csv
import io
import logging
import time
from dataclasses import dataclass

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

CACHE_TTL_SECONDS = 600
FETCH_TIMEOUT_SECONDS = 15.0
EXPORT_URL = "https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"


@dataclass(frozen=True)
class Court:
    turi: str
    viloyat: str
    nomi: str
    manzil: str = ""
    telefon: str = ""
    email: str = ""
    jadval_url: str = ""
    lat: float | None = None
    lon: float | None = None


@dataclass(frozen=True)
class StaffPage:
    """Staff phone list of one court, shown as-is."""

    viloyat: str
    nomi: str
    matn: str


_cache: tuple[float, list[Court]] | None = None
_staff_cache: tuple[float, list[StaffPage]] | None = None


def _to_float(value: str) -> float | None:
    try:
        return float(value.replace(",", ".")) if value.strip() else None
    except ValueError:
        return None


def parse_csv(text: str) -> list[Court]:
    """Rows without a court name or type are skipped; unknown columns are ignored."""
    courts: list[Court] = []
    for row in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        clean = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        if not clean.get("nomi") or not clean.get("turi"):
            continue
        courts.append(
            Court(
                turi=clean["turi"],
                viloyat=clean.get("viloyat", ""),
                nomi=clean["nomi"],
                manzil=clean.get("manzil", ""),
                telefon=clean.get("telefon", ""),
                email=clean.get("email", ""),
                jadval_url=clean.get("jadval_url", ""),
                lat=_to_float(clean.get("lat", "")),
                lon=_to_float(clean.get("lon", "")),
            )
        )
    return courts


def parse_staff_csv(text: str) -> list[StaffPage]:
    """Columns ``viloyat, nomi, matn``, or ``yo'l, matn`` where yo'l is "Viloyat / ... / Sud nomi".

    Rows without a region, court name or text are skipped; repeated (viloyat, nomi) pairs keep the first row.
    """
    pages: dict[tuple[str, str], StaffPage] = {}
    for row in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        clean = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        viloyat, nomi = clean.get("viloyat", ""), clean.get("nomi", "")
        if not nomi and clean.get("yo'l"):
            parts = [p.strip() for p in clean["yo'l"].split("/") if p.strip() and p.strip() != "➡️"]
            if len(parts) >= 2:
                viloyat, nomi = parts[0], parts[-1]
        matn = clean.get("matn", "")
        if viloyat and nomi and matn:
            pages.setdefault((viloyat, nomi), StaffPage(viloyat=viloyat, nomi=nomi, matn=matn))
    return list(pages.values())


async def _download(sheet_id: str, gid: str) -> str:
    url = EXPORT_URL.format(sheet_id=sheet_id, gid=gid)
    async with httpx.AsyncClient(timeout=FETCH_TIMEOUT_SECONDS, follow_redirects=True) as client:
        response = await client.get(url)
        response.raise_for_status()
    return response.text


async def _fetch() -> list[Court]:
    return parse_csv(await _download(settings.COURTS_SHEET_ID, settings.COURTS_SHEET_GID))


async def load_staff() -> list[StaffPage]:
    """Cached staff pages; same caching and error rules as :func:`load_courts`."""
    global _staff_cache
    if not settings.COURTS_STAFF_SHEET_ID:
        return []
    now = time.monotonic()
    if _staff_cache is not None and now - _staff_cache[0] < CACHE_TTL_SECONDS:
        return _staff_cache[1]
    try:
        text = await _download(settings.COURTS_STAFF_SHEET_ID, settings.COURTS_STAFF_SHEET_GID)
        pages = parse_staff_csv(text)
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not load court staff sheet: %s", e)
        return _staff_cache[1] if _staff_cache is not None else []
    _staff_cache = (now, pages)
    return pages


def staff_regions(pages: list[StaffPage]) -> list[str]:
    return unique([p.viloyat for p in pages])


def staff_in(pages: list[StaffPage], viloyat: str) -> list[tuple[int, StaffPage]]:
    return [(i, p) for i, p in enumerate(pages) if p.viloyat == viloyat]


async def load_courts() -> list[Court]:
    """Cached court list; on a fetch error the last good copy is kept. Never raises."""
    global _cache
    if not settings.COURTS_SHEET_ID:
        return []
    now = time.monotonic()
    if _cache is not None and now - _cache[0] < CACHE_TTL_SECONDS:
        return _cache[1]
    try:
        courts = await _fetch()
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not load courts sheet: %s", e)
        return _cache[1] if _cache is not None else []
    _cache = (now, courts)
    return courts


def invalidate_cache() -> None:
    global _cache, _staff_cache
    _cache = None
    _staff_cache = None


def unique(values: list[str]) -> list[str]:
    """Distinct non-empty values in first-seen order (keeps the sheet's ordering)."""
    return list(dict.fromkeys(v for v in values if v))


def court_types(courts: list[Court]) -> list[str]:
    return unique([c.turi for c in courts])


def regions(courts: list[Court], turi: str) -> list[str]:
    return unique([c.viloyat for c in courts if c.turi == turi])


def courts_in(courts: list[Court], turi: str, viloyat: str) -> list[tuple[int, Court]]:
    """(index in the full list, court) pairs; the index goes into callback data."""
    return [(i, c) for i, c in enumerate(courts) if c.turi == turi and c.viloyat == viloyat]

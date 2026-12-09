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


_cache: tuple[float, list[Court]] | None = None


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


async def _fetch() -> list[Court]:
    url = EXPORT_URL.format(sheet_id=settings.COURTS_SHEET_ID, gid=settings.COURTS_SHEET_GID)
    async with httpx.AsyncClient(timeout=FETCH_TIMEOUT_SECONDS, follow_redirects=True) as client:
        response = await client.get(url)
        response.raise_for_status()
    return parse_csv(response.text)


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
    global _cache
    _cache = None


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

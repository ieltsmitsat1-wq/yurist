"""Services catalog from the Google Sheet: parsing, mirroring into ``services`` and bot keyboards."""

from collections.abc import AsyncIterator, Iterator
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.bot.handlers.public.services import saved_region_service, sheet_catalog_kb, sheet_region_kb
from app.core.config import settings
from app.db.base import Base
from app.db.models.service import Service
from app.services import services_sheet

engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [Base.metadata.tables[Service.__tablename__]]

CSV = """Tr,Hizmat nomi,Hizmat narxi,Qiyin holat uchun narx,Viloyat
1,Telefon orqali konsultatsiya,110ming so'm,,
,Tergovda qatnashish,150$,100$,Toshkent
,Tergovda  qatnashish ,200$,150$,Namangan
,Tergovda qatnashish,999$,,Toshkent
,,50$,,
,Narxsiz xizmat,,,
"""


@pytest.fixture(autouse=True)
def sheet_on(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(settings, "SERVICES_SHEET_ID", "sheet-id")
    services_sheet.invalidate_cache()
    yield
    services_sheet.invalidate_cache()


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


def test_request_service_prefers_murojaat_row_for_region_then_phone() -> None:
    from app.services.consultation_offer import pick_request_service

    def svc(title: str) -> Service:
        return Service(title_uz=title, title_ru=title, price="1", service_type="sheet")

    phone = svc("Telefon orqali konsultatsiya")
    general, buxoro = svc("Huquqshunosga murojaat"), svc("Huquqshunosga murojaat — Buxoro")
    assert pick_request_service([phone, general, buxoro], "Buxoro") is buxoro
    assert pick_request_service([phone, buxoro, general], "Toshkent shahri") is general
    assert pick_request_service([phone, svc("Tergov — Toshkent")], "Toshkent shahri") is phone
    assert pick_request_service([svc("Tergov")], "Andijon") is None

    office = svc("Huquqshunosga murojaat (ofis) — Namangan")
    assert pick_request_service([general, office], "Namangan", office=True) is office
    assert pick_request_service([general, office], "Namangan") is general  # phone never gets office price
    assert pick_request_service([phone], "Namangan", office=True) is None


def test_parse_skips_incomplete_rows_and_keeps_first_duplicate() -> None:
    rows = services_sheet.parse_csv(CSV)
    assert [(r.title, r.price) for r in rows] == [
        ("Telefon orqali konsultatsiya", "110ming so'm"),
        ("Tergovda qatnashish — Toshkent", "150$"),
        ("Tergovda qatnashish — Namangan", "200$"),
    ]
    assert not hasattr(rows[1], "hard_price")  # the hard-case column is ignored


async def test_sync_never_shows_hard_case_price(session: AsyncSession) -> None:
    # A row mirrored before the change still carries the old hard-case text.
    stale = Service(
        title_uz="Tergovda qatnashish — Toshkent",
        title_ru="Tergovda qatnashish — Toshkent",
        price="150$",
        service_type=services_sheet.SHEET_SERVICE_TYPE,
        description_uz="Qiyin holat uchun narx: 100$",
        description_ru="Цена для сложного случая: 100$",
    )
    session.add(stale)
    await session.commit()

    with patch("app.services.services_sheet._download", AsyncMock(return_value=CSV)):
        await services_sheet.sync_catalog(session)
    for s in (await session.execute(select(Service))).scalars():
        assert s.description_uz is None
        assert s.description_ru is None
    await session.refresh(stale)
    assert stale.is_active is True and stale.price == "150$"

    from app.bot.handlers.business.messages import format_services_catalog_text

    services = list((await session.execute(select(Service))).scalars())
    for lang in ("uz", "ru"):
        text = format_services_catalog_text(services, lang).lower()
        assert "qiyin" not in text and "сложн" not in text and "100$" not in text


async def _active(session: AsyncSession) -> dict[str, str]:
    res = await session.execute(select(Service).where(Service.is_active.is_(True)))
    return {s.title_uz: s.price for s in res.scalars()}


async def test_sync_replaces_catalog_and_follows_sheet_edits(session: AsyncSession) -> None:
    old = Service(title_uz="Eski xizmat", title_ru="Old", price="150 000 so'm", service_type="consultation")
    session.add(old)
    await session.commit()

    with patch("app.services.services_sheet._download", AsyncMock(return_value=CSV)):
        await services_sheet.sync_catalog(session)
    assert await _active(session) == {
        "Telefon orqali konsultatsiya": "110ming so'm",
        "Tergovda qatnashish — Toshkent": "150$",
        "Tergovda qatnashish — Namangan": "200$",
    }
    await session.refresh(old)
    assert old.is_active is False  # switched off, not deleted
    ids_before = {s.title_uz: s.id for s in (await session.execute(select(Service))).scalars()}

    edited = CSV.replace("110ming so'm", "120ming so'm").replace("200$,150$,Namangan", "200$,150$,Andijon")
    edited += ",Yangi xizmat,1 000 000,,\n"
    services_sheet.invalidate_cache()
    with patch("app.services.services_sheet._download", AsyncMock(return_value=edited)):
        await services_sheet.sync_catalog(session)
    assert await _active(session) == {
        "Telefon orqali konsultatsiya": "120ming so'm",
        "Tergovda qatnashish — Toshkent": "150$",
        "Tergovda qatnashish — Andijon": "200$",
        "Yangi xizmat": "1 000 000",
    }
    ids_after = {s.title_uz: s.id for s in (await session.execute(select(Service))).scalars()}
    assert ids_after["Telefon orqali konsultatsiya"] == ids_before["Telefon orqali konsultatsiya"]


async def test_unreadable_sheet_leaves_catalog_alone(session: AsyncSession) -> None:
    session.add(Service(title_uz="Eski", title_ru="Old", price="1", service_type="consultation"))
    await session.commit()
    with patch("app.services.services_sheet._download", AsyncMock(side_effect=RuntimeError("down"))):
        assert await services_sheet.sync_catalog(session) == []
    assert await _active(session) == {"Eski": "1"}


async def test_catalog_groups_regions_behind_one_button(session: AsyncSession) -> None:
    with patch("app.services.services_sheet._download", AsyncMock(return_value=CSV)):
        rows = await services_sheet.sync_catalog(session)
    services = list((await session.execute(select(Service))).scalars())
    by_title = {s.title_uz: s.id for s in services}

    kb = sheet_catalog_kb(rows, services, "uz")
    data = [row[0].callback_data for row in kb.inline_keyboard]
    assert data == [f"buy_service:{by_title['Telefon orqali konsultatsiya']}", "svc:g:1", "contact_lawyer"]

    regions = sheet_region_kb(rows, services, 1, "uz")
    assert regions is not None
    assert [row[0].callback_data for row in regions.inline_keyboard] == [
        f"svc:r:{by_title['Tergovda qatnashish — Toshkent']}",
        f"svc:r:{by_title['Tergovda qatnashish — Namangan']}",
        "back_to_services",
    ]
    assert [row[0].text for row in regions.inline_keyboard[:2]] == ["📍 Toshkent", "📍 Namangan"]
    assert sheet_region_kb(rows, services, 9, "uz") is None

    # A saved region skips the region step; an unknown or ambiguous one does not.
    picked = saved_region_service(rows, services, 1, "Namangan viloyati")
    assert picked is not None and picked.title_uz == "Tergovda qatnashish — Namangan"
    assert saved_region_service(rows, services, 1, "Xorazm") is None
    assert saved_region_service(rows, services, 1, None) is None

"""The personal consultation card: full-card text, its price, and the update of the old default."""

from collections.abc import AsyncIterator
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.bot.handlers.business.messages import format_services_catalog_text
from app.bot.handlers.public.services import format_service_details_text
from app.db.base import Base
from app.db.models.service import Service
from app.services import payment_service as ps
from app.services.payment_service import PaymentService

engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [Base.metadata.tables[Service.__tablename__]]

OLD_RU = "45-минутная индивидуальная консультация"


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


def _old_default() -> Service:
    return Service(
        title_uz=ps._OLD_CONSULTATION_TITLE_UZ,
        title_ru="📞 Индивидуальная консультация адвоката",
        description_uz=ps._OLD_CONSULTATION_DESC_UZ,
        description_ru=OLD_RU,
        price=ps._OLD_CONSULTATION_PRICE,
        service_type="consultation",
    )


def test_full_card_is_shown_as_written_with_the_price() -> None:
    price = PaymentService.format_service_price(ps.CONSULTATION_PRICE)
    text = format_service_details_text(ps.CONSULTATION_TITLE_UZ, ps.CONSULTATION_CARD_UZ, price, "uz")
    assert text.startswith("<b>⚖ SHAXSIY HUQUQIY KONSULTATSIYA</b>\n\nHuquqiy muammongiz")
    assert "💰 Xizmat narxi: 110 000 so‘m" in text
    assert "{narx}" not in text
    assert "Rasmiy narxi" not in text and "Bajarilish muddati" not in text
    assert text.endswith("👇 Konsultatsiyadan foydalanish uchun quyidagi to‘lov yoki bog‘lanish usulini tanlang.")

    ru = format_service_details_text(ps.CONSULTATION_TITLE_RU, ps.CONSULTATION_CARD_RU, price, "ru")
    assert "💰 Стоимость услуги: 110 000 so‘m" in ru and "Срок исполнения" not in ru


def test_ordinary_description_keeps_the_usual_card() -> None:
    text = format_service_details_text("Audit", "Shartnoma tekshirish", "300 000 so'm", "uz")
    assert "💵 <b>Rasmiy narxi:</b> 300 000 so'm" in text and "Bajarilish muddati" in text


def test_charged_amount_is_110_000() -> None:
    assert PaymentService.extract_numeric_amount(ps.CONSULTATION_PRICE) == Decimal(110000)
    default = next(d for d in ps.DEFAULT_LEGAL_SERVICES if d["service_type"] == "consultation")
    assert default["title_uz"] == ps.CONSULTATION_TITLE_UZ
    assert default["price"] == ps.CONSULTATION_PRICE


async def test_old_unedited_card_is_updated_once(session: AsyncSession) -> None:
    old = _old_default()
    session.add(old)
    await session.commit()

    assert await PaymentService.refresh_unedited_defaults(session) == 1
    await session.refresh(old)
    assert old.title_uz == ps.CONSULTATION_TITLE_UZ
    assert old.description_uz == ps.CONSULTATION_CARD_UZ
    assert old.description_ru == ps.CONSULTATION_CARD_RU
    assert old.price == ps.CONSULTATION_PRICE
    assert old.service_type == "consultation" and old.is_active is True
    assert await PaymentService.refresh_unedited_defaults(session) == 0  # nothing left to update


async def test_card_edited_by_admin_is_left_alone(session: AsyncSession) -> None:
    edited = _old_default()
    edited.price = "175 000 so'm"
    session.add(edited)
    await session.commit()

    assert await PaymentService.refresh_unedited_defaults(session) == 0
    row = (await session.execute(select(Service))).scalar_one()
    assert row.price == "175 000 so'm" and row.title_uz == ps._OLD_CONSULTATION_TITLE_UZ


def test_business_catalog_lists_full_card_by_title_and_price() -> None:
    svc = Service(
        title_uz=ps.CONSULTATION_TITLE_UZ,
        title_ru=ps.CONSULTATION_TITLE_RU,
        description_uz=ps.CONSULTATION_CARD_UZ,
        description_ru=ps.CONSULTATION_CARD_RU,
        price=ps.CONSULTATION_PRICE,
        service_type="consultation",
    )
    for lang in ("uz", "ru"):
        text = format_services_catalog_text([svc], lang)
        assert "110 000 so‘m" in text
        assert "{narx}" not in text and "21 kun" not in text and "21 день" not in text

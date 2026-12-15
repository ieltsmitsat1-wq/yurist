"""Helplines: the checked catalog, the one-time refresh of old defaults and the bot messages."""

from collections.abc import AsyncGenerator
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.types import Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot.handlers.public.helplines import (
    format_helplines,
    format_quick_numbers,
    handle_helpline_category_click,
    handle_helplines_menu,
)
from app.db.models.helpline import Helpline
from app.services.helpline_catalog import (
    CATEGORY_ORDER,
    DEFAULT_HELPLINES,
    LEGACY_DEFAULTS,
    QUICK_NUMBERS,
)
from app.services.helpline_service import HelplineService, split_phone_numbers

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [Helpline.metadata.tables["helplines"]]
SOURCES = Path(__file__).resolve().parent.parent / "docs" / "helplines_sources.md"


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Helpline.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Helpline.metadata.drop_all, tables=TABLES)


async def _all(session: AsyncSession) -> list[Helpline]:
    return list((await session.execute(select(Helpline))).scalars())


def _old_row(category_uz: str, org_uz: str, phone: str) -> Helpline:
    return Helpline(
        category_uz=category_uz,
        category_ru="Старое",
        organization_uz=org_uz,
        organization_ru=org_uz,
        phone_number=phone,
    )


# --- catalog ---------------------------------------------------------------------------------


def test_every_number_has_a_source() -> None:
    sources = SOURCES.read_text(encoding="utf-8")
    for item in DEFAULT_HELPLINES:
        for number in split_phone_numbers(item["phone_number"]):
            assert number in sources, f"{number} ({item['organization_uz']}) has no source"


def test_catalog_is_clean() -> None:
    pairs = [(i["organization_uz"], i["phone_number"]) for i in DEFAULT_HELPLINES]
    assert len(pairs) == len(set(pairs))
    known = set(CATEGORY_ORDER)
    for item in DEFAULT_HELPLINES:
        assert (item["category_uz"], item["category_ru"]) in known
        assert len(item["category_uz"]) <= 100 and len(item["category_ru"]) <= 100
        assert len(item["organization_uz"]) <= 255 and len(item["organization_ru"]) <= 255
        assert len(item["phone_number"]) <= 50
        assert item["description_uz"] and item["description_ru"]
    # Every category button has numbers behind it.
    assert {(i["category_uz"], i["category_ru"]) for i in DEFAULT_HELPLINES} == known


def test_unconfirmed_old_numbers_are_gone() -> None:
    numbers = {n for i in DEFAULT_HELPLINES for n in split_phone_numbers(i["phone_number"])}
    for old in ["1630", "191", "1084", "1161", "1038", "1100", "150", "1176"]:
        assert old not in numbers
    # 1144 is O'zkomnazorat's number, not the Supreme Court's.
    supreme = [i for i in DEFAULT_HELPLINES if i["organization_uz"] == "Oliy sud"]
    assert supreme and "1144" not in supreme[0]["phone_number"]


def test_quick_numbers_are_in_the_catalog() -> None:
    numbers = {n for i in DEFAULT_HELPLINES for n in split_phone_numbers(i["phone_number"])}
    for number, _uz, _ru in QUICK_NUMBERS:
        assert number in numbers


def test_split_phone_numbers() -> None:
    assert split_phone_numbers("1007 / +998 71 232-10-07") == ["1007", "+998 71 232-10-07"]
    assert split_phone_numbers("112") == ["112"]


# --- seeding and refresh ---------------------------------------------------------------------


async def test_empty_table_gets_the_catalog_in_order(session: AsyncSession) -> None:
    await HelplineService.seed_default_helplines(session)
    assert len(await _all(session)) == len(DEFAULT_HELPLINES)
    assert await HelplineService.get_active_categories(session) == CATEGORY_ORDER
    # A fresh catalog is not "old": the refresh leaves it alone.
    assert await HelplineService.refresh_unedited_defaults(session) == 0
    assert len(await _all(session)) == len(DEFAULT_HELPLINES)


async def test_refresh_replaces_untouched_old_rows_only(session: AsyncSession) -> None:
    session.add_all(
        [
            _old_row("Huquqni muhofaza qiluvchi organlar", "Davlat xavfsizlik xizmati (DXX)", "1630"),
            _old_row("Huquqni muhofaza qiluvchi organlar", "Milliy gvardiya ishonch telefoni", "191"),
            _old_row("Favqulodda va ijtimoiy yordam", "Tez tibbiy yordam", "103"),
            # Edited by the admin (number changed): stays.
            _old_row("Sud tizimi", "Oliy sud (Call-markaz & Ishonch telefoni)", "1144"),
            # Added by the admin: stays.
            _old_row("Mahalliy", "Tuman hokimligi", "+998 71 000-00-00"),
        ]
    )
    await session.commit()

    added = await HelplineService.refresh_unedited_defaults(session)
    assert added == len(DEFAULT_HELPLINES)

    rows = await _all(session)
    pairs = {(r.organization_uz, r.phone_number) for r in rows}
    assert ("Davlat xavfsizlik xizmati (DXX)", "1630") not in pairs
    assert ("Milliy gvardiya ishonch telefoni", "191") not in pairs
    assert ("Oliy sud (Call-markaz & Ishonch telefoni)", "1144") in pairs
    assert ("Tuman hokimligi", "+998 71 000-00-00") in pairs
    assert ("Davlat xavfsizlik xizmati", "1520") in pairs
    assert len(rows) == len(DEFAULT_HELPLINES) + 2
    # "Tez tibbiy yordam 103" moved to the new category, once.
    ambulance = [r for r in rows if r.phone_number == "103"]
    assert [r.category_uz for r in ambulance] == [CATEGORY_ORDER[0][0]]

    # New categories first, in order; the admin's own categories after them.
    categories = await HelplineService.get_active_categories(session)
    assert categories[: len(CATEGORY_ORDER)] == CATEGORY_ORDER
    assert {c[0] for c in categories[len(CATEGORY_ORDER):]} == {"Sud tizimi", "Mahalliy"}

    # It runs once: a second start changes nothing, even after the admin deletes a number.
    await session.delete(next(r for r in rows if r.organization_uz == "Mudofaa vazirligi"))
    await session.commit()
    assert await HelplineService.refresh_unedited_defaults(session) == 0
    assert len(await _all(session)) == len(DEFAULT_HELPLINES) + 1


async def test_refresh_does_not_duplicate_a_number_the_admin_has(session: AsyncSession) -> None:
    session.add_all(
        [
            _old_row("Huquqni muhofaza qiluvchi organlar", "Milliy gvardiya ishonch telefoni", "191"),
            _old_row(CATEGORY_ORDER[1][0], "Bosh prokuratura", "1007 / +998 71 232-10-07"),
        ]
    )
    await session.commit()
    added = await HelplineService.refresh_unedited_defaults(session)
    assert added == len(DEFAULT_HELPLINES) - 1
    rows = await _all(session)
    assert sum(1 for r in rows if r.organization_uz == "Bosh prokuratura") == 1


def test_legacy_list_covers_old_service_defaults() -> None:
    assert ("Davlat xavfsizlik xizmati (DXX)", "1630") in LEGACY_DEFAULTS
    assert ("O'zbekiston Respublikasi Bosh prokuraturasi", "1007") in LEGACY_DEFAULTS


# --- messages --------------------------------------------------------------------------------


def _row(org: str, phone: str, desc: str | None = None) -> Helpline:
    return Helpline(
        category_uz="Favqulodda xizmatlar",
        category_ru="Экстренные службы",
        organization_uz=org,
        organization_ru=org + " RU",
        phone_number=phone,
        description_uz=desc,
        description_ru=desc,
    )


def test_category_message_puts_each_number_in_monospace() -> None:
    text = format_helplines(
        "Favqulodda xizmatlar",
        [_row("Bosh prokuratura", "1007 / +998 71 232-10-07", "Shikoyat"), _row("A <b>&", "112")],
        "uz",
    )
    assert "☎️ <code>1007</code> · <code>+998 71 232-10-07</code> — <b>Bosh prokuratura</b>" in text
    assert "└ <i>Shikoyat</i>" in text
    assert text.startswith("🚨 <b>Favqulodda xizmatlar</b>")
    assert "A &lt;b&gt;&amp;" in text  # admin text is escaped
    assert "nusxa olinadi" in text


def test_quick_numbers_both_languages() -> None:
    uz = format_quick_numbers("uz")
    ru = format_quick_numbers("ru")
    assert "<code>112</code> — Favqulodda xizmat" in uz
    assert "<code>112</code> — Экстренная служба" in ru
    assert "Eng kerakli raqamlar" in uz and "Самые нужные номера" in ru


async def test_menu_and_category_flow(session: AsyncSession) -> None:
    user = MagicMock()
    user.language = "uz"

    menu = MagicMock(spec=Message)
    menu.answer = AsyncMock()
    await handle_helplines_menu(menu, session, user)
    text = menu.answer.call_args[0][0]
    assert "<code>1146</code>" in text
    kb = menu.answer.call_args[1]["reply_markup"]
    buttons = [b.text for row in kb.keyboard for b in row]
    assert buttons[: len(CATEGORY_ORDER)] == [f"📂 {uz}" for uz, _ru in CATEGORY_ORDER]
    assert buttons[-1] == "🔙 Asosiy menyuga qaytish"

    click = MagicMock(spec=Message)
    click.text = f"📂 {CATEGORY_ORDER[1][0]}"
    click.answer = AsyncMock()
    await handle_helpline_category_click(click, session, user)
    text = click.answer.call_args[0][0]
    assert "<code>1007</code>" in text
    assert "<code>1520</code>" in text
    assert len(text) < 4096


async def test_russian_category_click(session: AsyncSession) -> None:
    user = MagicMock()
    user.language = "ru"
    await HelplineService.seed_default_helplines(session)
    click = MagicMock(spec=Message)
    click.text = f"📂 {CATEGORY_ORDER[3][1]}"
    click.answer = AsyncMock()
    await handle_helpline_category_click(click, session, user)
    text = click.answer.call_args[0][0]
    assert "Женщины, дети и семья" in text
    assert "<code>1246</code>" in text
    assert "скопировать" in text


def test_every_catalog_category_has_its_own_emoji() -> None:
    from app.services.helpline_catalog import CATEGORY_ORDER, DEFAULT_CATEGORY_EMOJI, category_emoji

    for uz, ru in CATEGORY_ORDER:
        assert category_emoji(uz) != DEFAULT_CATEGORY_EMOJI
        assert category_emoji(uz) == category_emoji(ru)
    assert category_emoji("Admin qo'shgan bo'lim") == DEFAULT_CATEGORY_EMOJI


def test_menu_text_has_one_emoji_per_quick_number_and_a_hint() -> None:
    from app.bot.handlers.public.helplines import format_menu
    from app.services.helpline_catalog import QUICK_EMOJI

    for lang in ("uz", "ru"):
        text = format_menu(lang)
        for number, _uz, _ru in QUICK_NUMBERS:
            assert f"{QUICK_EMOJI[number]} <code>{number}</code>" in text
    assert "nusxa olinadi" in format_menu("uz")
    assert "скопировать" in format_menu("ru")


# --- moving from the previous catalog --------------------------------------------------------


def _row_from(fields: tuple[str, str, str, str, str, str, str, int]) -> Helpline:
    keys = (
        "category_uz", "category_ru", "organization_uz", "organization_ru",
        "phone_number", "description_uz", "description_ru", "order",
    )
    return Helpline(**dict(zip(keys, fields, strict=True)))


async def test_refresh_moves_the_previous_catalog_to_the_new_sections(session: AsyncSession) -> None:
    from app.services.helpline_catalog_history import CATALOG_2026_12_14

    previous = sorted(CATALOG_2026_12_14)
    edited = next(f for f in previous if f[2] == "Raqobat qo'mitasi")
    rows = [_row_from(f) for f in previous if f is not edited]
    changed = _row_from(edited)
    changed.description_uz = "Admin o'zgartirgan matn"
    rows += [changed, _old_row("Mahalliy", "Tuman hokimligi", "+998 71 000-00-00")]
    session.add_all(rows)
    await session.commit()

    assert await HelplineService.refresh_unedited_defaults(session) > 0
    result = await _all(session)
    pairs = [(r.organization_uz, r.phone_number) for r in result]
    # Every checked number is there once; the admin's edit and own row stay.
    for item in DEFAULT_HELPLINES:
        assert pairs.count((item["organization_uz"], item["phone_number"])) == 1
    assert any(r.description_uz == "Admin o'zgartirgan matn" for r in result)
    assert ("Tuman hokimligi", "+998 71 000-00-00") in pairs
    # No row is left in a section the bot no longer has, apart from the admin's.
    current = {uz for uz, _ru in CATEGORY_ORDER}
    leftovers = {r.category_uz for r in result} - current
    assert leftovers == {"Mahalliy", edited[0]}
    # Runs once.
    assert await HelplineService.refresh_unedited_defaults(session) == 0


async def test_refresh_keeps_rows_the_new_catalog_did_not_change(session: AsyncSession) -> None:
    from app.services.helpline_catalog_history import CATALOG_2026_12_14

    unchanged = [f for f in CATALOG_2026_12_14 if f[2] == "Yagona favqulodda xizmat"]
    assert unchanged
    session.add(_row_from(unchanged[0]))
    await session.commit()
    first_id = (await _all(session))[0].id
    await HelplineService.refresh_unedited_defaults(session)
    ids = [r.id for r in await _all(session) if r.phone_number == "112"]
    assert ids == [first_id]


def _routers_before_helplines() -> list[object]:
    """The bot's routers in the order app/bot/main.py includes them, up to the helplines router."""
    import re

    import app.bot.main as bot_main

    source = Path(bot_main.__file__).read_text(encoding="utf-8")
    names = re.findall(r"dp\.include_router\((\w+)\)", source)
    assert "helplines_router" in names
    return [getattr(bot_main, name) for name in names[: names.index("helplines_router") + 1]]


async def _first_handler(router: object, message: Message, data: dict[str, object]) -> str | None:
    """Name of the first message handler (in router order) whose filters accept the message."""
    from aiogram import Router

    assert isinstance(router, Router)
    ok, _ = await router.message.check_root_filters(message, **data)
    if not ok:
        return None
    for handler in router.message.handlers:
        passed, _ = await handler.check(message, **data)
        if passed:
            return f"{handler.callback.__module__}.{handler.callback.__name__}"
    for sub in router.sub_routers:
        found = await _first_handler(sub, message, data)
        if found:
            return found
    return None


@pytest.mark.parametrize("lang", ["uz", "ru"])
async def test_every_helpline_section_button_reaches_the_helplines_handler(lang: str) -> None:
    """«📂 Favqulodda xizmatlar» once opened the price list because "xizmatlar" looks like a price question."""
    from aiogram.fsm.context import FSMContext

    routers = _routers_before_helplines()
    for uz, ru in CATEGORY_ORDER:
        text = f"📂 {uz if lang == 'uz' else ru}"
        message = Message.model_validate(
            {
                "message_id": 1,
                "date": 0,
                "chat": {"id": 1, "type": "private"},
                "from": {"id": 1, "is_bot": False, "first_name": "T"},
                "text": text,
            }
        )
        data: dict[str, object] = {
            "bot": MagicMock(),
            "event_from_user": message.from_user,
            "event_chat": message.chat,
            "raw_state": None,
            "state": MagicMock(spec=FSMContext),
            "session": MagicMock(spec=AsyncSession),
            "user": MagicMock(language=lang),
        }
        found = None
        for router in routers:
            found = await _first_handler(router, message, data)
            if found:
                break
        assert found == "app.bot.handlers.public.helplines.handle_helpline_category_click", (text, found)


# --- sections by type (15.12.2026) -----------------------------------------------------------


def _section_of(org_uz: str) -> str:
    found = [i["category_uz"] for i in DEFAULT_HELPLINES if i["organization_uz"] == org_uz]
    assert len(found) == 1, org_uz
    return str(found[0])


def test_each_body_sits_in_the_section_of_its_type() -> None:
    from app.services.helpline_catalog import (
        CAT_AGENCY,
        CAT_EMERGENCY,
        CAT_HEALTH,
        CAT_JUSTICE,
        CAT_LAW,
        CAT_MINISTRY,
        CAT_REGION,
    )

    # The enforcement bureau is a law-enforcement body, not a court.
    assert _section_of("Majburiy ijro byurosi") == CAT_LAW[0]
    assert {i["category_uz"] for i in DEFAULT_HELPLINES if i["organization_uz"].startswith("Oliy sud")} == {
        CAT_JUSTICE[0]
    }
    assert all(
        i["organization_uz"].startswith("Oliy sud")
        for i in DEFAULT_HELPLINES
        if i["category_uz"] == CAT_JUSTICE[0]
    )
    assert _section_of("Mudofaa vazirligi") == CAT_MINISTRY[0]
    assert _section_of("Ichki ishlar vazirligi") == CAT_LAW[0]
    assert _section_of("Favqulodda vaziyatlar vazirligi") == CAT_EMERGENCY[0]
    assert _section_of("Yoshlar ishlari agentligi") == CAT_AGENCY[0]
    # Ministries section holds ministries only; committees and agencies hold no ministry.
    for item in DEFAULT_HELPLINES:
        if item["category_uz"] == CAT_MINISTRY[0]:
            assert item["organization_uz"].endswith("vazirligi"), item["organization_uz"]
        if item["category_uz"] in {CAT_AGENCY[0], CAT_REGION[0]}:
            assert "vazirligi" not in item["organization_uz"], item["organization_uz"]
    # All 20 ministries listed on gov.uz are in the bot, each in exactly one section.
    ministries = [i["organization_uz"] for i in DEFAULT_HELPLINES if i["organization_uz"].endswith("vazirligi")]
    assert len(ministries) == len(set(ministries)) == 20
    assert {_section_of(m) for m in ministries} == {CAT_MINISTRY[0], CAT_LAW[0], CAT_EMERGENCY[0], CAT_HEALTH[0]}


def test_every_region_has_its_hokimlik() -> None:
    from app.services.helpline_catalog import CAT_REGION

    regions = [i for i in DEFAULT_HELPLINES if i["category_uz"] == CAT_REGION[0]]
    assert len(regions) == 14  # 12 regions, Tashkent city, Karakalpakstan


@pytest.mark.parametrize("lang", ["uz", "ru"])
def test_every_section_message_fits_one_telegram_message(lang: str) -> None:
    for uz, ru in CATEGORY_ORDER:
        rows = [Helpline(**item) for item in DEFAULT_HELPLINES if item["category_uz"] == uz]
        text = format_helplines(uz if lang == "uz" else ru, rows, lang)
        assert len(text) < 4096, (uz, len(text))


def test_long_section_is_split_between_entries() -> None:
    from app.bot.handlers.public.helplines import split_for_telegram

    entry = "☎️ <code>1000</code> — <b>Tashkilot</b>\n└ <i>Izoh</i>"
    text = "\n\n".join([entry] * 200)
    parts = split_for_telegram(text)
    assert len(parts) > 1
    assert all(len(p) <= 4000 for p in parts)
    assert "\n\n".join(parts) == text
    assert split_for_telegram("qisqa") == ["qisqa"]


async def test_refresh_moves_the_seven_section_catalog_to_the_new_sections(session: AsyncSession) -> None:
    from app.services.helpline_catalog_history import CATALOG_2026_12_14_SECTIONS

    session.add_all([_row_from(f) for f in sorted(CATALOG_2026_12_14_SECTIONS)])
    await session.commit()
    assert await HelplineService.refresh_unedited_defaults(session) > 0
    result = await _all(session)
    pairs = [(r.organization_uz, r.phone_number) for r in result]
    for item in DEFAULT_HELPLINES:
        assert pairs.count((item["organization_uz"], item["phone_number"])) == 1
    assert len(result) == len(DEFAULT_HELPLINES)
    mib = [r for r in result if r.organization_uz == "Majburiy ijro byurosi"]
    assert [r.category_uz for r in mib] == ["Huquqni muhofaza qilish organlari"]
    assert await HelplineService.refresh_unedited_defaults(session) == 0

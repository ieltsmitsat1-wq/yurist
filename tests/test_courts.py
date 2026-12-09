"""«⚖️ Sudlar»: Google Sheet CSV parsing, cache, navigation views and handlers."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.types import Message

from app.bot.handlers.public import courts as h
from app.services import courts_sheet as cs

CSV = (
    "﻿turi,viloyat,nomi,manzil,telefon,email,jadval_url,lat,lon\n"
    "Oliy sud,,O'zbekiston Respublikasi Oliy sudi,\"100186, Toshkent shahar, A.Qodiriy ko'chasi, 1-uy\","
    "(71) 239-02-74,info@supcourt.uz,https://example.uz/jadval,41.32,69.25\n"
    "Jinoyat ishlari bo'yicha,Toshkent shahri,Jinoyat ishlari bo'yicha Bektemir tuman sudi,Bektemir,,,,,\n"
    "Jinoyat ishlari bo'yicha,Toshkent shahri,Toshkent shahar sudi,,,,,,\n"
    "Jinoyat ishlari bo'yicha,Jizzax viloyati,Jizzax viloyat sudi,,,,,x,\n"
    ",,,,,,,,\n"
    "Fuqarolik ishlari bo'yicha,Toshkent shahri,,bo'sh nom — tashlanadi,,,,,\n"
)


@pytest.fixture(autouse=True)
def _reset(monkeypatch: pytest.MonkeyPatch) -> None:
    cs.invalidate_cache()
    monkeypatch.setattr(cs.settings, "COURTS_SHEET_ID", "sheet123")


def test_parse_csv_skips_blank_rows_and_reads_coordinates() -> None:
    courts = cs.parse_csv(CSV)
    assert [c.nomi for c in courts][:2] == ["O'zbekiston Respublikasi Oliy sudi", "Jinoyat ishlari bo'yicha Bektemir tuman sudi"]
    assert len(courts) == 4
    assert courts[0].lat == 41.32 and courts[0].manzil.startswith("100186")
    assert courts[3].lat is None  # "x" is not a number
    assert cs.court_types(courts) == ["Oliy sud", "Jinoyat ishlari bo'yicha"]
    assert cs.regions(courts, "Jinoyat ishlari bo'yicha") == ["Toshkent shahri", "Jizzax viloyati"]
    assert [i for i, _ in cs.courts_in(courts, "Jinoyat ishlari bo'yicha", "Toshkent shahri")] == [1, 2]


@pytest.mark.asyncio
async def test_load_courts_caches_and_keeps_last_good_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    fetch = AsyncMock(return_value=cs.parse_csv(CSV))
    monkeypatch.setattr(cs, "_fetch", fetch)
    assert len(await cs.load_courts()) == 4
    assert len(await cs.load_courts()) == 4
    fetch.assert_awaited_once()

    monkeypatch.setattr(cs, "_cache", (-cs.CACHE_TTL_SECONDS * 2, fetch.return_value))  # expired
    monkeypatch.setattr(cs, "_fetch", AsyncMock(side_effect=RuntimeError("network")))
    assert len(await cs.load_courts()) == 4


@pytest.mark.asyncio
async def test_load_courts_without_sheet_or_on_first_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cs, "_fetch", AsyncMock(side_effect=RuntimeError("network")))
    assert await cs.load_courts() == []
    monkeypatch.setattr(cs.settings, "COURTS_SHEET_ID", "")
    assert await cs.load_courts() == []


def _data(kb: object) -> list[str]:
    return [b.callback_data or b.url or "" for row in kb.inline_keyboard for b in row]  # type: ignore[attr-defined]


def test_views_navigation() -> None:
    courts = cs.parse_csv(CSV)
    _, kb = h.types_view(courts, "uz")
    assert _data(kb) == ["crt:t:0", "crt:t:1"]

    supreme = h.type_view(courts, 0, "uz")  # no regions -> courts directly
    assert supreme is not None and _data(supreme[1]) == ["crt:c:0", "crt:home"]

    criminal = h.type_view(courts, 1, "uz")
    assert criminal is not None and _data(criminal[1]) == ["crt:r:1:0", "crt:r:1:1", "crt:home"]

    region = h.region_view(courts, 1, 0, "uz")
    assert region is not None and _data(region[1]) == ["crt:c:1", "crt:c:2", "crt:t:1"]
    assert h.region_view(courts, 1, 9, "uz") is None

    card = h.court_view(courts, 0, "uz")
    assert card is not None
    assert "(71) 239-02-74" in card[0] and "info@supcourt.uz" in card[0]
    assert _data(card[1]) == ["https://example.uz/jadval", "https://maps.google.com/?q=41.32,69.25", "crt:t:0"]
    bektemir = h.court_view(courts, 1, "uz")
    assert bektemir is not None and _data(bektemir[1]) == ["crt:r:1:0"]
    assert h.court_view(courts, 99, "uz") is None


@pytest.mark.asyncio
async def test_menu_handler_empty_and_full(monkeypatch: pytest.MonkeyPatch) -> None:
    message = MagicMock()
    message.answer = AsyncMock()
    monkeypatch.setattr(cs, "load_courts", AsyncMock(return_value=[]))
    await h.handle_courts_menu(message, None)
    assert "yuklanmadi" in message.answer.await_args.args[0]

    monkeypatch.setattr(cs, "load_courts", AsyncMock(return_value=cs.parse_csv(CSV)))
    await h.handle_courts_menu(message, SimpleNamespace(language="ru"))  # type: ignore[arg-type]
    assert "Суды" in message.answer.await_args.args[0]


@pytest.mark.asyncio
async def test_callback_edits_and_handles_stale_index(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cs, "load_courts", AsyncMock(return_value=cs.parse_csv(CSV)))
    message = MagicMock(spec=Message)
    message.edit_text = AsyncMock()
    callback = MagicMock()
    callback.message = message
    callback.answer = AsyncMock()

    callback.data = "crt:c:0"
    await h.cb_courts(callback, None)
    assert "Oliy sudi" in message.edit_text.await_args.args[0]

    callback.data = "crt:c:77"
    await h.cb_courts(callback, None)
    assert callback.answer.await_args.kwargs.get("show_alert") is True
    assert "Sud turini" in message.edit_text.await_args.args[0]

    callback.data = "crt:r:x:1"
    await h.cb_courts(callback, None)
    assert callback.answer.await_args.kwargs.get("show_alert") is True

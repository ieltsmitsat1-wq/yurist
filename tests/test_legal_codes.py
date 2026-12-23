"""«📚 Kodekslar»: the catalog, reading Lex.uz pages, the DOCX/PDF files, the cache, handlers."""

import io
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from aiogram.types import Message
from fastapi import HTTPException, UploadFile
from pypdf import PdfReader, PdfWriter
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.v1 import legal_codes as api
from app.bot import menu_sections
from app.bot.handlers.public import codes as h
from app.db.base import Base
from app.db.models.legal_code_file import LegalCodeFile
from app.db.models.legal_code_upload import LegalCodeUpload
from app.services import legal_codes as lc
from app.services.ai.law_sources import is_lex_url
from app.services.docx_builder import docx_paragraphs

TOOLBAR = (
    '<div class="lx_elem2"><div class="lx_elem3"><span>Ҳужжатга таклиф юбориш</span></div></div>'
)


def _block(kind: str, text: str, elem_id: str) -> str:
    return f'<div class="{kind} lx_elem">{TOOLBAR}<div id="{elem_id}">{text}</div></div>'


def _page(*blocks: str) -> str:
    return "<html><body><div class='docBody__content'>" + "".join(blocks) + "</div></body></html>"


CYR_PAGE = _page(
    _block("ACT_TITLE", "ЎЗБЕКИСТОН РЕСПУБЛИКАСИНИНГ ОИЛА КОДЕКСИ", "1"),
    _block("TEXT_HEADER_DEFAULT", "1-боб. Умумий қоидалар", "2"),
    _block("CLAUSE_DEFAULT", "1-модда. Оила тўғрисидаги қонунчилик", "10"),
    _block("ACT_TEXT", "Оила давлат муҳофазасидадир.", "11"),
    '<div class="CHANGES_ORIGINS lx_no_select">(ЎРҚ-683-сонли Қонун таҳририда)</div>',
    _block("ACT_TEXT lx_no_select", "Изоҳ: LexUZ шарҳи", "12"),
    _block("CLAUSE_DEFAULT", "26<sup>1</sup>-модда. Никоҳ", "20"),
    _block("ACT_TEXT", "Никоҳ ихтиёрийдир.", "21"),
)
LAT_PAGE = _page(
    _block("TEXT_HEADER_DEFAULT", "1-bob. Umumiy qoidalar", "2"),
    _block("CLAUSE_DEFAULT", "1-modda. Oila to'g'risidagi qonunchilik", "10"),
    _block("ACT_TEXT", "Oila davlat muhofazasidadir.", "11"),
    _block("CLAUSE_DEFAULT", "2-modda. Nikoh", "20"),
    _block("ACT_TEXT", "Nikoh ixtiyoriydir.", "21"),
)


# --- Catalog ---------------------------------------------------------------------------------


def test_catalog_has_the_main_codes_with_lex_links() -> None:
    keys = [c.key for c in lc.CODES]
    assert len(keys) == len(set(keys)) == 20
    titles = {c.title_uz for c in lc.CODES}
    assert {
        "Jinoyat kodeksi",
        "Ma'muriy javobgarlik to'g'risidagi kodeks",
        "Mehnat kodeksi",
    } <= titles
    for code in lc.CODES:
        assert code.uz_id > 0 and code.ru_id > 0 and code.uz_id != code.ru_id
        for variant in lc.VARIANTS:
            assert is_lex_url(code.page_url(variant))
            assert code.file_title(variant)


def test_page_urls_per_edition() -> None:
    criminal = lc.CODES[0]
    assert criminal.page_url(lc.LAT) == "https://lex.uz/docs/-111453"
    assert criminal.page_url(lc.CYR) == "https://lex.uz/docs/111453"
    assert criminal.page_url(lc.RU) == "https://lex.uz/ru/docs/111457"
    assert criminal.title("ru") == "Уголовный кодекс"
    assert criminal.file_title(lc.CYR) == "Жиноят кодекси"


def test_codes_section_is_registered_and_off_by_default() -> None:
    section = menu_sections.SECTIONS_BY_KEY["codes"]
    assert section.default_enabled is False
    assert menu_sections.section_for_text("📚 Kodekslar") is section
    assert menu_sections.section_for_text("/kodeks") is section


# --- Reading the page ------------------------------------------------------------------------


def test_parse_blocks_keeps_order_kinds_and_skips_notes() -> None:
    blocks = lc.parse_blocks(CYR_PAGE)
    assert [b.kind for b in blocks] == [
        lc.HEADING,
        lc.HEADING,
        lc.ARTICLE,
        lc.TEXT,
        lc.ARTICLE,
        lc.TEXT,
    ]
    assert blocks[4].text == "26-1-модда. Никоҳ"
    assert all("LexUZ" not in b.text and "ЎРҚ-683" not in b.text for b in blocks)


def test_script_detection_and_transliteration() -> None:
    cyr = lc.parse_blocks(CYR_PAGE)
    assert lc.is_mostly_cyrillic(cyr)
    assert not lc.is_mostly_cyrillic(lc.parse_blocks(LAT_PAGE))
    assert lc.to_latin(cyr)[3].text == "Oila davlat muhofazasidadir."


# --- DOCX --------------------------------------------------------------------------------------


def test_build_code_docx_has_title_source_and_text() -> None:
    on = datetime(2026, 12, 14, tzinfo=UTC)
    data = lc.build_code_docx(
        "Oila kodeksi", lc.LAT, lc.parse_blocks(LAT_PAGE), "https://lex.uz/docs/-104720", on
    )
    paragraphs = docx_paragraphs(data)
    assert paragraphs[0] == "OILA KODEKSI"
    assert "https://lex.uz/docs/-104720" in paragraphs[1] and "14.12.2026" in paragraphs[1]
    assert "Nikoh ixtiyoriydir." in paragraphs
    assert "o'girildi" not in paragraphs[1]

    translit = lc.build_code_docx(
        "Oila kodeksi", lc.LAT, [], "https://lex.uz/docs/-104720", on, transliterated=True
    )
    assert "o'girildi" in docx_paragraphs(translit)[1]


# --- PDF -------------------------------------------------------------------------------------


def _pdf_text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() for page in reader.pages)


def test_build_code_pdf_has_title_source_and_text_in_both_scripts() -> None:
    on = datetime(2026, 12, 14, tzinfo=UTC)
    data = lc.build_code_pdf(
        "Оила кодекси", lc.CYR, lc.parse_blocks(CYR_PAGE), "https://lex.uz/docs/104720", on
    )
    assert data.startswith(b"%PDF")
    text = _pdf_text(data)
    assert "ОИЛА КОДЕКСИ" in text
    assert "https://lex.uz/docs/104720" in text and "14.12.2026" in text
    assert "Никоҳ ихтиёрийдир." in text and "26-1-модда" in text
    assert "LexUZ шарҳи" not in text

    latin = lc.build_code_pdf(
        "Oila kodeksi",
        lc.LAT,
        [lc.TextBlock(lc.TEXT, "Oʻgʻil va qiz — tengdir.\tTab")],
        "https://lex.uz/docs/-104720",
        on,
        transliterated=True,
    )
    latin_text = _pdf_text(latin)
    assert "Oʻgʻil va qiz" in latin_text and "o'girildi" in latin_text


def test_long_text_breaks_into_numbered_pages() -> None:
    blocks = [lc.TextBlock(lc.ARTICLE, f"{i}-modda. Sarlavha") for i in range(300)]
    blocks += [lc.TextBlock(lc.TEXT, "Matn " * 200) for _ in range(100)]
    data = lc.build_code_pdf(
        "Soliq kodeksi", lc.LAT, blocks, "https://lex.uz/docs/-4674902", datetime.now(UTC)
    )
    reader = PdfReader(io.BytesIO(data))
    assert len(reader.pages) > 10
    assert reader.pages[1].extract_text().strip().endswith("2")


def test_pdf_looks_like_a_book() -> None:
    blocks = [
        lc.TextBlock(lc.HEADING, "UMUMIY QISM"),
        lc.TextBlock(lc.HEADING, "1-bob. Asosiy qoidalar"),
        lc.TextBlock(lc.ARTICLE, "1-modda. Kodeksning vazifalari"),
        lc.TextBlock(lc.TEXT, "Matn " * 400),
        lc.TextBlock(lc.HEADING, "2-bob. Boshqa qoidalar"),
        lc.TextBlock(lc.ARTICLE, "2-modda. Amal qilishi"),
        lc.TextBlock(lc.TEXT, "Matn " * 400),
    ]
    on = datetime(2026, 12, 14, tzinfo=UTC)
    data = lc.build_code_pdf("Jinoyat kodeksi", lc.LAT, blocks, "https://lex.uz/docs/-111453", on)
    reader = PdfReader(io.BytesIO(data))

    cover = reader.pages[0].extract_text()
    assert "O'ZBEKISTON RESPUBLIKASI" in cover and "JINOYAT KODEKSI" in cover
    assert "14.12.2026" in cover and "Toshkent" in cover and "2026" in cover
    assert not cover.strip().endswith("1")  # no page number on the cover

    contents = reader.pages[2].extract_text()
    assert "MUNDARIJA" in contents and "1-bob. Asosiy qoidalar" in contents
    assert reader.pages[3].extract_text().strip().endswith("4")  # numbered, with running head
    assert "JINOYAT KODEKSI" in reader.pages[3].extract_text()

    outline = [item.title for item in reader.outline if not isinstance(item, list)]
    assert outline[0] == "UMUMIY QISM"
    assert any("1-bob" in str(item) for item in reader.outline)


def test_pdf_without_headings_has_no_contents_page() -> None:
    on = datetime(2026, 12, 14, tzinfo=UTC)
    data = lc.build_code_pdf(
        "Кодекс", lc.RU, [lc.TextBlock(lc.TEXT, "Текст.")], "https://lex.uz/ru/docs/1", on
    )
    text = _pdf_text(data)
    assert "РЕСПУБЛИКА УЗБЕКИСТАН" in text and "Ташкент" in text
    assert "СОДЕРЖАНИЕ" not in text


def test_local_date_is_tashkent() -> None:
    assert lc.local_date(datetime(2026, 12, 14, 20, 0, tzinfo=UTC)) == "15.12.2026"
    assert lc.local_date(datetime(2026, 12, 14, 10, 0)) == "14.12.2026"  # noqa: DTZ001


def test_file_name_per_edition() -> None:
    on = datetime(2026, 12, 14, tzinfo=UTC)
    assert lc.file_name(lc.CODES[0], lc.LAT, on) == "Jinoyat_kodeksi_lotin_2026-12-14.docx"
    assert lc.file_name(lc.CODES[0], lc.RU, on).endswith("_rus_2026-12-14.docx")
    assert lc.file_name(lc.CODES[0], lc.CYR, on, lc.PDF).endswith("_kirill_2026-12-14.pdf")
    assert lc.cache_variant(lc.LAT, lc.DOCX) == lc.LAT
    assert lc.cache_variant(lc.LAT, lc.PDF) == "lat-pdf2"
    assert all(len(lc.cache_variant(v, f)) <= 8 for v in lc.VARIANTS for f in lc.FORMATS)


def _client(pages: dict[str, tuple[int, str]]) -> httpx.AsyncClient:
    def respond(request: httpx.Request) -> httpx.Response:
        status, body = pages.get(str(request.url), (404, ""))
        return httpx.Response(status, text=body)

    return httpx.AsyncClient(transport=httpx.MockTransport(respond))


async def test_build_code_file_latin_from_latin_page() -> None:
    family = next(c for c in lc.CODES if c.key == "ok")
    client = _client({family.page_url(lc.LAT): (200, LAT_PAGE)})
    built = await lc.build_code_file(family, lc.LAT, client)
    assert built.source_url == "https://lex.uz/docs/-104720"
    assert built.file_name.startswith("Oila_kodeksi_lotin_")
    assert "Nikoh ixtiyoriydir." in docx_paragraphs(built.data)

    pdf = await lc.build_code_file(family, lc.LAT, client, fmt=lc.PDF)
    assert pdf.file_name.endswith(".pdf") and pdf.data.startswith(b"%PDF")
    assert "Nikoh ixtiyoriydir." in _pdf_text(pdf.data)


async def test_build_code_file_latin_falls_back_to_cyrillic_transliterated() -> None:
    family = next(c for c in lc.CODES if c.key == "ok")
    client = _client({family.page_url(lc.CYR): (200, CYR_PAGE)})  # Latin page: 404
    built = await lc.build_code_file(family, lc.LAT, client)
    paragraphs = docx_paragraphs(built.data)
    assert "Nikoh ixtiyoriydir." in paragraphs
    assert "o'girildi" in paragraphs[1]


async def test_build_code_file_errors() -> None:
    family = next(c for c in lc.CODES if c.key == "ok")
    with pytest.raises(lc.CodeTextError):  # a page that is not the document
        await lc.build_code_file(family, lc.RU, _client({family.page_url(lc.RU): (200, "<html/>")}))
    with pytest.raises(httpx.HTTPStatusError):
        await lc.build_code_file(family, lc.CYR, _client({}))


# --- Cache and handlers ----------------------------------------------------------------------


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[
                Base.metadata.tables[LegalCodeFile.__tablename__],
                Base.metadata.tables[LegalCodeUpload.__tablename__],
            ],
        )
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as s:
        yield s
    await engine.dispose()


def _built(at: datetime) -> lc.BuiltFile:
    return lc.BuiltFile(b"docx", "Jinoyat_kodeksi_lotin.docx", "https://lex.uz/docs/-111453", at)


async def test_cache_save_update_and_freshness(session: AsyncSession) -> None:
    now = datetime.now(UTC)
    await lc.CodeFileCache.save(session, "jk", lc.LAT, "file-1", _built(now - timedelta(hours=30)))
    row = await lc.CodeFileCache.get(session, "jk", lc.LAT)
    assert row is not None and row.file_id == "file-1"
    assert not lc.CodeFileCache.is_fresh(row, now)

    await lc.CodeFileCache.save(session, "jk", lc.LAT, "file-2", _built(now))
    row = await lc.CodeFileCache.get(session, "jk", lc.LAT)
    assert row is not None and row.file_id == "file-2" and lc.CodeFileCache.is_fresh(row, now)
    assert await lc.CodeFileCache.get(session, "jk", lc.RU) is None


def _message() -> MagicMock:
    message = MagicMock(spec=Message)
    message.chat = MagicMock(id=10)
    message.bot = MagicMock()
    message.bot.send_chat_action = AsyncMock()
    status = MagicMock()
    status.delete = AsyncMock()
    message.answer = AsyncMock(return_value=status)
    sent = MagicMock()
    sent.document.file_id = "tg-file-id"
    message.answer_document = AsyncMock(return_value=sent)
    return message


async def test_send_code_file_builds_once_then_reuses_file_id(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    build = AsyncMock(return_value=_built(datetime.now(UTC)))
    monkeypatch.setattr(lc, "build_code_file", build)
    message = _message()

    await h.send_code_file(message, session, 0, lc.LAT, "uz")
    assert build.await_count == 1
    first = message.answer_document.await_args_list[0]
    assert first.args[0].filename == "Jinoyat_kodeksi_lotin.docx"
    assert "Jinoyat kodeksi" in first.kwargs["caption"]

    await h.send_code_file(message, session, 0, lc.LAT, "uz")
    assert build.await_count == 1  # served from the cache
    assert message.answer_document.await_args_list[1].args[0] == "tg-file-id"


async def test_send_code_file_pdf_is_built_and_cached_apart_from_docx(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    await lc.CodeFileCache.save(session, "jk", lc.LAT, "docx-id", _built(datetime.now(UTC)))
    build = AsyncMock(return_value=_built(datetime.now(UTC)))
    monkeypatch.setattr(lc, "build_code_file", build)
    message = _message()

    await h.send_code_file(message, session, 0, lc.LAT, "uz", lc.PDF)
    assert build.await_count == 1
    assert build.await_args is not None and build.await_args.kwargs["fmt"] == lc.PDF
    row = await lc.CodeFileCache.get(session, "jk", "lat-pdf2")
    assert row is not None and row.file_id == "tg-file-id"
    docx_row = await lc.CodeFileCache.get(session, "jk", lc.LAT)
    assert docx_row is not None and docx_row.file_id == "docx-id"


async def test_send_code_file_when_lex_fails(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(lc, "build_code_file", AsyncMock(side_effect=httpx.ConnectError("down")))
    message = _message()
    await h.send_code_file(message, session, 0, lc.RU, "ru")
    message.answer_document.assert_not_awaited()
    text = message.answer.await_args_list[-1].args[0]
    assert text == h.TEXTS["failed"]["ru"]
    kb = message.answer.await_args_list[-1].kwargs["reply_markup"]
    assert kb.inline_keyboard[0][0].url == "https://lex.uz/ru/docs/111457"

    # With an older copy on hand, that copy is sent instead.
    old = datetime.now(UTC) - timedelta(days=3)
    await lc.CodeFileCache.save(session, "jk", lc.RU, "old-file", _built(old))
    message = _message()
    await h.send_code_file(message, session, 0, lc.RU, "ru")
    call = message.answer_document.await_args
    assert call.args[0] == "old-file"
    assert lc.local_date(old) in call.kwargs["caption"]


def _all_buttons(kb: object) -> list[object]:
    return [b for row in kb.inline_keyboard for b in row]  # type: ignore[attr-defined]


def test_views() -> None:
    text, kb = h.home_view("uz")
    buttons = _all_buttons(kb)
    assert "Kodekslar" in text and len(buttons) == len(lc.CODES)
    assert all(len((b.callback_data or "").encode()) <= 64 for b in buttons)  # type: ignore[attr-defined]

    view = h.code_view(0, "ru")
    assert view is not None
    card_buttons = _all_buttons(view[1])
    assert card_buttons[0].url == "https://lex.uz/ru/docs/111457"  # type: ignore[attr-defined]
    data = [b.callback_data for b in card_buttons[1:]]  # type: ignore[attr-defined]
    assert data == [
        "kdx:f:0:lat",
        "kdx:p:0:lat",
        "kdx:f:0:cyr",
        "kdx:p:0:cyr",
        "kdx:f:0:ru",
        "kdx:p:0:ru",
        "kdx:home",
    ]
    assert card_buttons[2].text.startswith("📕 PDF")  # type: ignore[attr-defined]
    assert h.code_view(0, "uz")[1].inline_keyboard[0][0].url == "https://lex.uz/docs/-111453"  # type: ignore[index]
    assert h.code_view(99, "uz") is None


async def test_callbacks(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    message = MagicMock(spec=Message)
    message.edit_text = AsyncMock()
    callback = MagicMock()
    callback.message = message
    callback.answer = AsyncMock()

    callback.data = "kdx:c:2"
    await h.cb_codes(callback, session, None)
    assert "Mehnat kodeksi" in message.edit_text.await_args.args[0]

    send = AsyncMock()
    monkeypatch.setattr(h, "send_code_file", send)
    callback.data = "kdx:f:2:cyr"
    await h.cb_codes(callback, session, None)
    assert send.await_args is not None
    assert send.await_args.args[2:] == (2, "cyr", "uz", lc.DOCX)

    callback.data = "kdx:p:5:ru"
    await h.cb_codes(callback, session, None)
    assert send.await_args.args[2:] == (5, "ru", "uz", lc.PDF)

    for bad in ("kdx:c:77", "kdx:f:2:xx", "kdx:p:2:xx", "kdx:p:99:lat", "kdx:f:x:lat", "kdx:zz"):
        callback.data = bad
        await h.cb_codes(callback, session, None)
        assert callback.answer.await_args.kwargs.get("show_alert") is True
    assert send.await_count == 2


# --- The team's own PDFs ---------------------------------------------------------------------


def _pdf(pages: int = 2) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=595, height=842)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_check_pdf_counts_pages_and_rejects_broken_files() -> None:
    data = _pdf(3)
    assert lc.check_pdf(data) == 3
    with pytest.raises(ValueError, match="PDF emas"):
        lc.check_pdf(b"PK\x03\x04 docx")
    with pytest.raises(ValueError, match="o'qib bo'lmadi"):
        lc.check_pdf(data[: len(data) // 3])  # cut off mid-upload


def _upload(data: bytes, name: str = "Jinoyat kodeksi.pdf") -> UploadFile:
    return UploadFile(file=io.BytesIO(data), filename=name)


async def test_api_upload_list_replace_and_delete(session: AsyncSession) -> None:
    out = await api.upload_pdf("jk", lc.LAT, _upload(_pdf()), session)
    assert out.file_name == "Jinoyat kodeksi.pdf" and out.file_size > 0

    codes = await api.list_codes(session)
    assert len(codes) == len(lc.CODES)
    jk = codes[0]
    assert [e.variant for e in jk.editions] == [lc.LAT, lc.CYR, lc.RU]
    assert jk.editions[0].upload is not None
    assert jk.editions[1].upload is None and jk.editions[2].upload is None

    # A new file replaces the old one and forgets its Telegram file_id.
    row = await lc.CodeUploads.get(session, "jk", lc.LAT)
    assert row is not None
    await lc.CodeUploads.remember_file_id(session, row, "old-id")
    await api.upload_pdf("jk", lc.LAT, _upload(_pdf(5), "yangi.pdf"), session)
    row = await lc.CodeUploads.get(session, "jk", lc.LAT)
    assert row is not None and row.file_name == "yangi.pdf" and row.tg_file_id is None
    assert len(await lc.CodeUploads.all(session)) == 1

    assert await api.delete_pdf("jk", lc.LAT, session) == {"ok": True}
    assert await lc.CodeUploads.get(session, "jk", lc.LAT) is None
    with pytest.raises(HTTPException) as err:
        await api.delete_pdf("jk", lc.LAT, session)
    assert err.value.status_code == 404


async def test_api_upload_rejects_bad_requests(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def status(key: str, variant: str, file: UploadFile) -> int:
        with pytest.raises(HTTPException) as err:
            await api.upload_pdf(key, variant, file, session)
        return err.value.status_code

    assert await status("nope", lc.LAT, _upload(_pdf())) == 404
    assert await status("jk", "de", _upload(_pdf())) == 404
    assert await status("jk", lc.LAT, _upload(_pdf(), "kodeks.docx")) == 400
    assert await status("jk", lc.LAT, _upload(b"not a pdf at all")) == 400
    monkeypatch.setattr(lc, "MAX_UPLOAD_BYTES", 100)
    assert await status("jk", lc.LAT, _upload(_pdf())) == 413
    assert await lc.CodeUploads.all(session) == []


async def test_send_code_file_prefers_the_uploaded_pdf(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = _pdf()
    await lc.CodeUploads.save(session, "jk", lc.RU, "УК.pdf", data)
    build = AsyncMock()
    monkeypatch.setattr(lc, "build_code_file", build)
    message = _message()

    await h.send_code_file(message, session, 0, lc.RU, "ru", lc.PDF)
    build.assert_not_awaited()
    first = message.answer_document.await_args_list[0]
    assert first.args[0].filename == "УК.pdf" and first.args[0].data == data
    row = await lc.CodeUploads.get(session, "jk", lc.RU)
    assert row is not None and row.tg_file_id == "tg-file-id"

    # The second time it goes by Telegram file_id, with no bytes read.
    await h.send_code_file(message, session, 0, lc.RU, "ru", lc.PDF)
    assert message.answer_document.await_args_list[1].args[0] == "tg-file-id"

    # DOCX and other editions still come from Lex.uz.
    build.return_value = _built(datetime.now(UTC))
    await h.send_code_file(message, session, 0, lc.RU, "ru")
    await h.send_code_file(message, session, 0, lc.LAT, "uz", lc.PDF)
    assert build.await_count == 2

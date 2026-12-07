"""Lex.uz parsing, transliteration and knowledge-base replacement."""

from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models.legal_chunk import LegalChunk
from app.services.ai.lexuz_ingest import LexUzSource, prepare_chunks, replace_document_chunks
from app.services.ai.lexuz_parser import build_chunks, parse_articles
from app.services.ai.rag import RAGService
from app.utils.translit import cyr_to_lat

TOOLBAR = '<div class="lx_elem2"><div class="lx_elem3"><span>Ҳужжатга таклиф юбориш</span></div></div>'


def _block(kind: str, text: str, elem_id: str) -> str:
    return f'<div class="{kind} lx_elem">{TOOLBAR}<div id="{elem_id}">{text}</div></div>'


PAGE = (
    "<html><body><div class='docBody__content'>"
    + _block("TEXT_HEADER_DEFAULT", "1-боб. Умумий қоидалар", "1")
    + _block("CLAUSE_DEFAULT", "1-модда. Оила тўғрисидаги қонунчилик", "10")
    + _block("ACT_TEXT", "Оила давлат муҳофазасидадир.", "11")
    + '<div class="CHANGES_ORIGINS lx_no_select">(ЎРҚ-683-сонли Қонун таҳририда)</div>'
    + _block("ACT_TEXT", "Никоҳ ихтиёрийдир.", "12")
    + _block("CLAUSE_DEFAULT", "26<sup>1</sup>-модда. Жисмоний шахс", "20")
    + _block("ACT_TEXT", "Ерга эгалик қилиш ҳуқуқи.", "21")
    + _block("CLAUSE_DEFAULT", "27-модда. Эски модда", "30")
    + _block("ACT_TEXT", "Кучини йўқотган", "31")
    + "</div></body></html>"
)


def test_translit_basic_rules() -> None:
    assert cyr_to_lat("Ўзбекистон Республикаси") == "O'zbekiston Respublikasi"
    assert cyr_to_lat("ер ва шаҳар") == "yer va shahar"
    assert cyr_to_lat("ҳуқуқ, ғалаба, қиз") == "huquq, g'alaba, qiz"
    assert cyr_to_lat("ШАРТНОМА") == "SHARTNOMA"
    assert cyr_to_lat("Сентябрь, 2024") == "Sentyabr, 2024"


def test_parse_articles_skips_notes_and_repealed() -> None:
    articles = parse_articles(PAGE)
    assert [a.number for a in articles] == ["1", "26-1"]
    first = articles[0]
    assert first.chapter == "1-боб. Умумий қоидалар"
    assert first.anchor == "10"
    assert first.paragraphs == ["Оила давлат муҳофазасидадир.", "Никоҳ ихтиёрийдир."]


def test_build_chunks_latin_with_heading() -> None:
    chunk = build_chunks(parse_articles(PAGE)[0])[0]
    assert chunk.article_number == "1-modda"
    assert chunk.chunk_text.startswith("1-modda. Oila to'g'risidagi qonunchilik\n")
    assert "Nikoh ixtiyoriydir." in chunk.chunk_text


def test_build_chunks_splits_long_articles() -> None:
    article = parse_articles(PAGE)[0]
    article.paragraphs = ["а" * 1500, "б" * 1500]
    chunks = build_chunks(article, max_chars=2000)
    assert len(chunks) == 2
    assert all(c.chunk_text.startswith("1-modda.") for c in chunks)


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as s:
        yield s
    await engine.dispose()


async def test_replace_document_chunks_swaps_rows(session: AsyncSession) -> None:
    source = LexUzSource(104720, "Oila kodeksi", replaces_urls=("https://lex.uz/docs/999",))
    session.add_all(
        [
            LegalChunk(law_title="old seed", chunk_text="x", lex_url="https://lex.uz/docs/104720"),
            LegalChunk(law_title="old ru", chunk_text="x", lex_url="https://lex.uz/docs/999"),
            LegalChunk(law_title="other law", chunk_text="x", lex_url="https://lex.uz/docs/1047201"),
        ]
    )
    await session.commit()

    chunks = prepare_chunks(source, PAGE)
    written = await replace_document_chunks(session, source, chunks, [None] * len(chunks))

    rows = (await session.execute(select(LegalChunk))).scalars().all()
    assert written == 2
    assert sorted(r.law_title for r in rows) == ["Oila kodeksi", "Oila kodeksi", "other law"]
    assert {r.lex_url for r in rows if r.law_title == "Oila kodeksi"} == {
        "https://lex.uz/docs/104720#10",
        "https://lex.uz/docs/104720#20",
    }


async def test_rag_search_error_keeps_session_usable(session: AsyncSession) -> None:
    session.add(LegalChunk(law_title="Oila kodeksi", chunk_text="aliment undiriladi"))
    await session.commit()
    rag = RAGService(client=object())
    with patch.object(rag, "_search", AsyncMock(side_effect=RuntimeError("db down"))):
        assert await rag.find_relevant_chunks("aliment undirish", session) == []
    found = await rag.find_relevant_chunks("aliment undirish", session)
    assert [c.law_title for c in found] == ["Oila kodeksi"]
    assert "📖 Oila kodeksi" in rag.format_chunks(found)

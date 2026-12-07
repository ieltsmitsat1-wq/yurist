"""Instagram RAG reads real legal_chunks rows and never breaks the caller's transaction."""

from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models.legal_chunk import LegalChunk
from app.services.ai.rag import RAGService
from app.services.instagram.lexuz_rag import LexUzRAGSkill


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as s:
        s.add_all(
            [
                LegalChunk(
                    law_title="O'zbekiston Respublikasi Oila kodeksi",
                    article_number="96-modda",
                    chunk_text="Ota-ona voyaga yetmagan bolalariga aliment to'lashi shart.",
                    lex_url="https://lex.uz/docs/104723",
                ),
                LegalChunk(
                    law_title="O'zbekiston Respublikasi Mehnat kodeksi",
                    article_number="161-modda",
                    chunk_text="Mehnat shartnomasini bekor qilish asoslari.",
                ),
            ]
        )
        await s.commit()
        yield s
    await engine.dispose()


async def test_retrieves_matching_article_from_db(session: AsyncSession) -> None:
    articles = await LexUzRAGSkill().retrieve_top_articles("aliment undirish", db_session=session)
    assert [a["article"] for a in articles] == ["96-modda"]
    assert articles[0]["url"] == "https://lex.uz/docs/104723"
    assert "aliment" in articles[0]["snippet"]


async def test_no_match_returns_empty(session: AsyncSession) -> None:
    assert await LexUzRAGSkill().retrieve_top_articles("kvartira", db_session=session) == []


async def test_search_error_keeps_session_usable(session: AsyncSession) -> None:
    rag = RAGService(client=object())
    skill = LexUzRAGSkill(rag_service=rag)
    with patch.object(rag, "_search", AsyncMock(side_effect=RuntimeError("db down"))):
        assert await skill.retrieve_top_articles("aliment undirish", db_session=session) == []
    articles = await skill.retrieve_top_articles("aliment undirish", db_session=session)
    assert len(articles) == 1

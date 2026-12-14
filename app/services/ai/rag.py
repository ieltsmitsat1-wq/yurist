"""RAG (Retrieval-Augmented Generation) service for Lex.uz legal knowledge base."""

import logging
from typing import Any

from google import genai
from google.genai import types
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.models.legal_chunk import LegalChunk
from app.services.ai.law_sources import LawSource, sources_from_chunks
from app.services.ai.pii_masker import PIIMasker

logger = logging.getLogger(__name__)


class RAGService:
    """Manages legal knowledge retrieval from pgvector with SQLite fallback."""

    def __init__(self, client: Any | None = None) -> None:
        if client is not None:
            self.client = client
        else:
            self.client = genai.Client(api_key=settings.GEMINI_API_KEY)

    async def get_embedding(self, text: str) -> list[float]:
        """Compute 1536-dim embedding vector using Gemini or fallback."""
        try:
            # Check Gemini client first
            if hasattr(self.client, "aio") and hasattr(self.client.aio, "models"):
                res = await self.client.aio.models.embed_content(
                    model=settings.GEMINI_EMBEDDING_MODEL,
                    contents=text,
                    config=types.EmbedContentConfig(output_dimensionality=1536),
                )
                if hasattr(res, "embeddings") and res.embeddings:
                    return [float(x) for x in res.embeddings[0].values]
                return []

            # OpenAI client compatibility fallback
            if hasattr(self.client, "embeddings") and hasattr(self.client.embeddings, "create"):
                response = await self.client.embeddings.create(
                    model=settings.EMBEDDING_MODEL,
                    input=text,
                )
                return list(response.data[0].embedding)

            return []
        except Exception as e:
            logger.error("Failed to generate embedding: %s", e)
            raise

    async def find_relevant_chunks(
        self,
        query: str,
        session: AsyncSession,
        limit: int = 3,
    ) -> list[LegalChunk]:
        """Shared retrieval for Telegram and Instagram: only articles close to the question.

        Runs inside a savepoint, so a failed search never aborts the caller's transaction.
        """
        if not query.strip():
            return []
        try:
            async with session.begin_nested():
                return await self._search(query, session, limit)
        except Exception as e:  # noqa: BLE001
            logger.warning("RAG search failed, answering without legal context: %s", e)
            return []

    async def _search(self, query: str, session: AsyncSession, limit: int) -> list[LegalChunk]:
        bind = session.bind
        if bind is None or bind.dialect.name == "sqlite":
            # Keyword matching for local SQLite dev
            words = [w.strip() for w in query.split() if len(w) > 3][:4]
            if not words:
                return []
            conditions = [LegalChunk.chunk_text.ilike(f"%{w}%") for w in words]
            conditions.extend(LegalChunk.law_title.ilike(f"%{w}%") for w in words)
            result = await session.execute(select(LegalChunk).where(or_(*conditions)).limit(limit))
            return list(result.scalars().all())

        # The embedding API is a third party too: personal numbers do not help the search.
        query_embedding = await self.get_embedding(PIIMasker.redact(query))
        if not query_embedding:
            return []
        distance = LegalChunk.embedding.cosine_distance(query_embedding).label("distance")
        stmt = (
            select(LegalChunk, distance)
            .where(LegalChunk.embedding.is_not(None))
            .order_by(distance)
            .limit(limit)
        )
        rows = (await session.execute(stmt)).all()
        logger.info(
            "RAG distances: %s",
            ", ".join(f"{r[0].law_title[:30]} {r[0].article_number}={float(r[1]):.3f}" for r in rows),
        )
        return [r[0] for r in rows if float(r[1]) <= settings.RAG_MAX_COSINE_DISTANCE]

    @staticmethod
    def format_chunks(chunks: list[LegalChunk]) -> str:
        sections = []
        for chunk in chunks:
            art = f" ({chunk.article_number})" if chunk.article_number else ""
            url = f" [Lex.uz: {chunk.lex_url}]" if chunk.lex_url else ""
            sections.append(f"📖 {chunk.law_title}{art}{url}:\n{chunk.chunk_text}")
        return "\n\n".join(sections)

    async def search_relevant_laws(
        self,
        query: str,
        session: AsyncSession,
        limit: int = 3,
    ) -> str:
        """Relevant articles formatted for the LLM prompt ("" when nothing matches)."""
        return self.format_chunks(await self.find_relevant_chunks(query, session, limit))

    async def search_with_sources(
        self,
        query: str,
        session: AsyncSession,
        limit: int = 3,
    ) -> tuple[str, list[LawSource]]:
        """Prompt context plus the same articles as Lex.uz sources to show the client."""
        chunks = await self.find_relevant_chunks(query, session, limit)
        return self.format_chunks(chunks), sources_from_chunks(chunks)

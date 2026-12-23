"""Skill 5: Lex.uz RAG & Legal Retrieval Skill (skill_lexuz_rag).

Conducts semantic search over Uzbekistan laws (Lex.uz) using vector embeddings
(gemini-embedding-2 / pgvector) and formats authoritative article citations.
"""

import logging
from typing import Any

logger = logging.getLogger(__name__)

_MAX_SNIPPET_CHARS = 1500


class LexUzRAGSkill:
    """Retrieves relevant Lex.uz articles and generates precise legal citations."""

    @classmethod
    def format_citation(cls, code_name: str, article_number: str) -> str:
        """Generate standardized citation phrase."""
        art = article_number.strip()
        if art.endswith(("-modda", "modda")):
            suffix = "siga"
        else:
            suffix = "-moddasiga" if not art.endswith("-") else "moddasiga"
            return f"O'zbekiston Respublikasi {code_name}ning {art}{suffix} muvofiq"
        return f"O'zbekiston Respublikasi {code_name}ning {art}{suffix} muvofiq"

    def __init__(self, rag_service: Any | None = None) -> None:
        self._rag_service = rag_service

    def _get_rag_service(self) -> Any:
        if self._rag_service is None:
            from app.services.ai.rag import RAGService

            self._rag_service = RAGService()
        return self._rag_service

    async def retrieve_top_articles(
        self,
        query_text: str,
        limit: int = 3,
        db_session: Any | None = None,
    ) -> list[dict[str, Any]]:
        """Articles matching the question from the shared knowledge base ([] when none match)."""
        if not query_text or db_session is None:
            return []
        chunks = await self._get_rag_service().find_relevant_chunks(query_text, db_session, limit)
        return [
            {
                "code": chunk.law_title,
                "article": chunk.article_number or "",
                "title": chunk.law_title,
                "snippet": chunk.chunk_text[:_MAX_SNIPPET_CHARS],
                "url": chunk.lex_url or "",
            }
            for chunk in chunks
        ]

    @classmethod
    def build_rag_context_block(cls, articles: list[dict[str, Any]]) -> str:
        """Plain-text article list; the LLM prompt wraps it in <legal_context>."""
        lines = []
        for art in articles:
            url = f" [Lex.uz: {art['url']}]" if art.get("url") else ""
            lines.append(f"- {art.get('code', 'Qonun')} {art.get('article', '')}{url}:\n"
                         f"{art.get('snippet', '')}")
        return "\n\n".join(lines)

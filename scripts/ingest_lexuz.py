"""Load Uzbek codes from Lex.uz into legal_chunks (shared by Telegram and Instagram).

Usage:
    python -m scripts.ingest_lexuz --dry-run            # parse only, print counts
    python -m scripts.ingest_lexuz --only 104720        # one code
    python -m scripts.ingest_lexuz                      # all codes in LEXUZ_SOURCES

Writes to the database in DATABASE_URL. Each code is replaced in its own transaction.
"""

import argparse
import asyncio
import logging

import httpx

from app.db.session import AsyncSessionLocal
from app.services.ai.lexuz_ingest import (
    LEXUZ_SOURCES,
    LexUzSource,
    embed_chunks,
    fetch_document,
    prepare_chunks,
    replace_document_chunks,
)
from app.services.ai.rag import RAGService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("ingest_lexuz")

PAUSE_BETWEEN_DOCS_SECONDS = 5.0


async def ingest(sources: list[LexUzSource], dry_run: bool) -> None:
    rag = None if dry_run else RAGService()
    headers = {"User-Agent": "Mozilla/5.0 (compatible; legal-kb-ingest/1.0)"}
    async with httpx.AsyncClient(headers=headers, timeout=120, follow_redirects=True) as client:
        for index, source in enumerate(sources):
            if index:
                await asyncio.sleep(PAUSE_BETWEEN_DOCS_SECONDS)
            page = await fetch_document(client, source.doc_id)
            chunks = prepare_chunks(source, page)
            articles = len({c.article_number for c in chunks})
            logger.info("%s: %d articles, %d chunks", source.law_title, articles, len(chunks))
            if not chunks:
                logger.warning("No articles parsed for %s; skipped", source.doc_id)
                continue
            if dry_run:
                logger.info("  sample: %s", chunks[0].chunk_text[:200].replace("\n", " | "))
                continue
            embeddings = await embed_chunks(rag, chunks)
            missing = sum(1 for e in embeddings if e is None)
            async with AsyncSessionLocal() as session:
                written = await replace_document_chunks(session, source, chunks, embeddings)
            logger.info("  saved %d rows (%d without embedding)", written, missing)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="parse only, write nothing")
    parser.add_argument("--only", type=int, nargs="*", help="Lex.uz document ids to load")
    args = parser.parse_args()
    sources = [s for s in LEXUZ_SOURCES if not args.only or s.doc_id in args.only]
    asyncio.run(ingest(sources, args.dry_run))


if __name__ == "__main__":
    main()

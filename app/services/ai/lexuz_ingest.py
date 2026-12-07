"""Load Uzbek codes from Lex.uz into the shared legal_chunks knowledge base."""

import asyncio
import logging
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import delete, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.legal_chunk import LegalChunk
from app.services.ai.lexuz_parser import build_chunks, parse_articles

logger = logging.getLogger(__name__)

LEXUZ_BASE = "https://lex.uz/docs/"


@dataclass(frozen=True)
class LexUzSource:
    doc_id: int
    law_title: str
    # Old seed rows of the same law stored under another document id (e.g. Russian edition)
    replaces_urls: tuple[str, ...] = ()


# Uzbek-language editions; IDs checked against each page title on 2026-12-07.
LEXUZ_SOURCES: tuple[LexUzSource, ...] = (
    LexUzSource(6445145, "O'zbekiston Respublikasi Konstitutsiyasi"),
    LexUzSource(111189, "O'zbekiston Respublikasi Fuqarolik kodeksi (birinchi qism)"),
    LexUzSource(
        180552,
        "O'zbekiston Respublikasi Fuqarolik kodeksi (ikkinchi qism)",
        replaces_urls=("https://lex.uz/docs/180550",),
    ),
    LexUzSource(104720, "O'zbekiston Respublikasi Oila kodeksi"),
    LexUzSource(6257288, "O'zbekiston Respublikasi Mehnat kodeksi"),
    LexUzSource(106136, "O'zbekiston Respublikasi Uy-joy kodeksi"),
    LexUzSource(152653, "O'zbekiston Respublikasi Yer kodeksi"),
    LexUzSource(111453, "O'zbekiston Respublikasi Jinoyat kodeksi"),
    LexUzSource(111460, "O'zbekiston Respublikasi Jinoyat-protsessual kodeksi"),
    LexUzSource(97664, "O'zbekiston Respublikasi Ma'muriy javobgarlik to'g'risidagi kodeksi"),
    LexUzSource(3517337, "O'zbekiston Respublikasi Fuqarolik protsessual kodeksi"),
    LexUzSource(3523891, "O'zbekiston Respublikasi Iqtisodiy protsessual kodeksi"),
    LexUzSource(4674902, "O'zbekiston Respublikasi Soliq kodeksi"),
)


@dataclass
class PreparedChunk:
    law_title: str
    article_number: str
    chunk_text: str
    lex_url: str


async def fetch_document(client: httpx.AsyncClient, doc_id: int) -> str:
    response = await client.get(f"{LEXUZ_BASE}{doc_id}")
    response.raise_for_status()
    return response.text


def prepare_chunks(source: LexUzSource, page_html: str) -> list[PreparedChunk]:
    prepared: list[PreparedChunk] = []
    for article in parse_articles(page_html):
        url = f"{LEXUZ_BASE}{source.doc_id}" + (f"#{article.anchor}" if article.anchor else "")
        for chunk in build_chunks(article):
            prepared.append(
                PreparedChunk(source.law_title, chunk.article_number, chunk.chunk_text, url)
            )
    return prepared


async def embed_chunks(
    rag: Any, chunks: list[PreparedChunk], concurrency: int = 4, retries: int = 3
) -> list[list[float] | None]:
    """Embed each chunk (title + text); a chunk that keeps failing gets None."""
    semaphore = asyncio.Semaphore(concurrency)

    async def one(chunk: PreparedChunk) -> list[float] | None:
        async with semaphore:
            for attempt in range(retries):
                try:
                    vector = await rag.get_embedding(f"{chunk.law_title}\n{chunk.chunk_text}")
                    return list(vector) if vector else None
                except Exception as e:  # noqa: BLE001
                    logger.warning("Embedding failed (%s, try %d): %s", chunk.article_number, attempt + 1, e)
                    await asyncio.sleep(2 ** attempt)
            return None

    return list(await asyncio.gather(*(one(c) for c in chunks)))


async def replace_document_chunks(
    session: AsyncSession,
    source: LexUzSource,
    chunks: list[PreparedChunk],
    embeddings: list[list[float] | None],
) -> int:
    """Swap this document's rows in one transaction; returns rows written."""
    prefix = f"{LEXUZ_BASE}{source.doc_id}"
    await session.execute(
        delete(LegalChunk).where(
            or_(
                LegalChunk.lex_url == prefix,
                LegalChunk.lex_url.like(f"{prefix}#%"),
                LegalChunk.lex_url.in_(source.replaces_urls),
            )
        )
    )
    session.add_all(
        LegalChunk(
            law_title=c.law_title[:255],
            article_number=c.article_number[:50],
            chunk_text=c.chunk_text,
            lex_url=c.lex_url,
            token_count=len(c.chunk_text) // 4,
            embedding=vector,
        )
        for c, vector in zip(chunks, embeddings, strict=True)
    )
    await session.commit()
    return len(chunks)

"""Law articles behind an AI answer, shown to the client with their Lex.uz links.

The RAG search already finds the articles the answer is built on; this module turns them into
a short "sources" block under the answer, so the client can open the article on lex.uz
and check it.

Only links on lex.uz are shown. When the answer names some of the articles, only those are
listed; when it names none, every article that was given to the model is listed, since each
one passed the relevance threshold of the search.
"""

import html
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol

MAX_SOURCES = 3

_LEX_URL_RE = re.compile(r"^https://(?:www\.)?lex\.uz/[^\s<>\"'`]*$")
_NUMBER_RE = re.compile(r"\d+")

HEADING = {"uz": "📚 Qonun manbalari:", "ru": "📚 Источники:"}


class _ChunkLike(Protocol):
    law_title: str
    article_number: str | None
    lex_url: str | None


@dataclass(frozen=True)
class LawSource:
    """One article the answer rests on."""

    law_title: str
    article: str
    url: str

    @property
    def label(self) -> str:
        return f"{self.law_title}, {self.article}" if self.article else self.law_title


def is_lex_url(url: str | None) -> bool:
    """True only for an https link on lex.uz."""
    return bool(url) and _LEX_URL_RE.match(url or "") is not None


def sources_from_chunks(chunks: Iterable[_ChunkLike]) -> list[LawSource]:
    """Articles with a valid Lex.uz link, in search order, without repeats."""
    seen: set[str] = set()
    sources: list[LawSource] = []
    for chunk in chunks:
        url = (chunk.lex_url or "").strip()
        if not is_lex_url(url) or url in seen:
            continue
        seen.add(url)
        title = " ".join((chunk.law_title or "").split())
        if not title:
            continue
        sources.append(LawSource(title, " ".join((chunk.article_number or "").split()), url))
    return sources


def _article_number(article: str) -> str | None:
    match = _NUMBER_RE.search(article)
    return match.group(0) if match else None


def is_cited(answer: str, source: LawSource) -> bool:
    """True when the answer names this article by number ("356-modda", "статья 356", "ст. 356")."""
    number = _article_number(source.article)
    if number is None:
        return False
    n = re.escape(number)
    pattern = (
        rf"(?<!\d){n}\s*-?\s*(?:modda|моддаси|статья|статьи|статье|ст\.)"
        rf"|(?:modda|статья|статьи|статье|статьёй|ст\.)\s*{n}(?!\d)"
    )
    return re.search(pattern, answer, re.IGNORECASE) is not None


def pick_sources(answer: str, sources: Sequence[LawSource]) -> list[LawSource]:
    """The articles to show under this answer, at most MAX_SOURCES."""
    cited = [s for s in sources if is_cited(answer, s)]
    return list(cited or sources)[:MAX_SOURCES]


def render_html(sources: Sequence[LawSource], lang: str) -> str:
    """Sources block for a Telegram HTML message ("" when there is nothing to show)."""
    if not sources:
        return ""
    lines = [HEADING["ru" if lang == "ru" else "uz"]]
    for source in sources:
        lines.append(
            f'• <a href="{html.escape(source.url, quote=True)}">{html.escape(source.label)}</a>'
        )
    return "\n".join(lines)


def render_plain(sources: Sequence[LawSource], lang: str) -> str:
    """The same block as plain text, for when Telegram refuses the HTML version."""
    if not sources:
        return ""
    lines = [HEADING["ru" if lang == "ru" else "uz"]]
    lines.extend(f"• {source.label}: {source.url}" for source in sources)
    return "\n".join(lines)

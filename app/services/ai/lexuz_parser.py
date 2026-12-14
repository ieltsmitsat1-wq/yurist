"""Split a Lex.uz document page into articles and retrieval chunks.

Lex.uz marks each block of the official text with a ``div`` carrying the ``lx_elem`` class;
its first class names the block type and the text sits in a child ``div[@id]``:

- ``CLAUSE_DEFAULT``: article heading ("15-модда. ...")
- ``ACT_TEXT`` / ``BY_DEFAULT``: article body paragraphs
- ``TEXT_HEADER_DEFAULT``: section/chapter heading
Editorial notes (amendment history, LexUZ comments) use ``lx_no_select`` and are skipped.
"""

import re
from dataclasses import dataclass, field

from lxml import html as lxml_html

from app.utils.translit import cyr_to_lat

BLOCK_XPATH = "//div[contains(concat(' ', normalize-space(@class), ' '), ' lx_elem ')]"
_HEADING_RE = re.compile(r"^(\d+(?:-\d+)?)\s*-\s*модда\.?\s*(.*)$", re.IGNORECASE)
_REPEALED_RE = re.compile(r"кучини\s+йўқотган", re.IGNORECASE)
_BODY_TYPES = {"ACT_TEXT", "BY_DEFAULT"}


@dataclass
class ParsedArticle:
    number: str  # "26-1" for 26¹
    title: str
    chapter: str = ""
    anchor: str = ""  # element id, usable as https://lex.uz/docs/<doc>#<anchor>
    paragraphs: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(self.paragraphs)


@dataclass
class ArticleChunk:
    article_number: str  # "26-1-modda"
    chunk_text: str


def block_text(block: lxml_html.HtmlElement) -> str:
    """Text of one ``lx_elem`` block (superscript article numbers become "26-1")."""
    target = block.find("./div[@id]")
    if target is None:
        return ""
    for sup in target.iter("sup"):
        sup.text = f"-{sup.text or ''}"
    return re.sub(r"\s+", " ", target.text_content()).strip()


def parse_articles(page_html: str) -> list[ParsedArticle]:
    """Return the document's articles in order, with Cyrillic text as published."""
    tree = lxml_html.fromstring(page_html)
    articles: list[ParsedArticle] = []
    chapter = ""
    current: ParsedArticle | None = None
    for block in tree.xpath(BLOCK_XPATH):
        kind = (block.get("class") or "").split()[0]
        text = block_text(block)
        if not text:
            continue
        if kind == "TEXT_HEADER_DEFAULT":
            chapter = text
            current = None
        elif kind == "CLAUSE_DEFAULT":
            match = _HEADING_RE.match(text)
            if match:
                target = block.find("./div[@id]")
                anchor = target.get("id", "") if target is not None else ""
                current = ParsedArticle(match.group(1), match.group(2).strip(), chapter, anchor)
                articles.append(current)
            else:
                current = None
        elif kind in _BODY_TYPES and current is not None:
            current.paragraphs.append(text)
    return [a for a in articles if a.paragraphs and not _is_repealed(a)]


def _is_repealed(article: ParsedArticle) -> bool:
    return bool(_REPEALED_RE.search(article.title)) or (
        len(article.paragraphs) == 1 and bool(_REPEALED_RE.search(article.paragraphs[0]))
    )


def build_chunks(article: ParsedArticle, max_chars: int = 2000) -> list[ArticleChunk]:
    """Latin-script chunks, each starting with the article heading so it stands on its own."""
    number = f"{article.number}-modda"
    heading = f"{number}. {cyr_to_lat(article.title)}".strip()
    chunks: list[ArticleChunk] = []
    buffer: list[str] = []
    size = 0
    for paragraph in (cyr_to_lat(p) for p in article.paragraphs):
        if buffer and size + len(paragraph) > max_chars:
            chunks.append(ArticleChunk(number, heading + "\n" + "\n".join(buffer)))
            buffer, size = [], 0
        buffer.append(paragraph)
        size += len(paragraph)
    if buffer:
        chunks.append(ArticleChunk(number, heading + "\n" + "\n".join(buffer)))
    return chunks

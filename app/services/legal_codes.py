"""«📚 Kodekslar»: the codes of Uzbekistan, their Lex.uz pages and DOCX/PDF files of the current text.

Lex.uz is the official national database of legislation. A code has three editions there:
the Uzbek text in Cyrillic (``lex.uz/docs/<id>``), the same document in Latin script
(``lex.uz/docs/-<id>``) and the Russian text, which is a separate document
(``lex.uz/ru/docs/<ru_id>``; Lex.uz marks some Russian texts as translations).

Codes are amended often, so the repository keeps no copy of their texts. A file is built from
the Lex.uz page when a client asks for it, and its Telegram ``file_id`` is reused for
``FILE_TTL``; after that the next request builds it again from the page as it is then.
Official documents, laws included, are not objects of copyright (Law ЎРҚ-42 of 20.07.2006,
article 8), so their texts may be passed on.
"""

import asyncio
import io
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import httpx
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt
from fpdf import FPDF
from fpdf.outline import OutlineSection
from lxml import html as lxml_html
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.legal_code_file import LegalCodeFile
from app.db.models.legal_code_upload import LegalCodeUpload
from app.services.ai.lexuz_parser import BLOCK_XPATH, block_text
from app.services.docx_builder import safe_filename
from app.utils.translit import cyr_to_lat

logger = logging.getLogger(__name__)

LAT = "lat"  # Uzbek, Latin script
CYR = "cyr"  # Uzbek, Cyrillic script
RU = "ru"  # Russian
VARIANTS: tuple[str, ...] = (LAT, CYR, RU)

DOCX = "docx"
PDF = "pdf"
FORMATS: tuple[str, ...] = (DOCX, PDF)

FILE_TTL = timedelta(hours=24)
# Telegram bots may send files up to 50 MB; keep a margin.
MAX_FILE_BYTES = 45 * 1024 * 1024
# A real code has hundreds of blocks; fewer than this means the page was not the document.
MIN_BLOCKS = 5
FETCH_TIMEOUT_SECONDS = 90.0
USER_AGENT = "Mozilla/5.0 (compatible; yurist-bot-codes/1.0)"
TASHKENT_TZ = timezone(timedelta(hours=5))
# DejaVu Sans covers Uzbek Latin (oʻ, gʻ) and Cyrillic (ў, қ, ғ, ҳ) and Russian.
FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"


def local_date(moment: datetime) -> str:
    """dd.mm.yyyy in Tashkent time (a naive value is taken as UTC, as SQLite returns it)."""
    aware = moment if moment.tzinfo else moment.replace(tzinfo=UTC)
    return aware.astimezone(TASHKENT_TZ).strftime("%d.%m.%Y")


@dataclass(frozen=True)
class LegalCode:
    """One code: its names and its Lex.uz document IDs (Uzbek and Russian editions)."""

    key: str
    title_uz: str
    title_ru: str
    title_cyr: str
    uz_id: int
    ru_id: int

    def title(self, lang: str) -> str:
        """Button and card name in the user's language."""
        return self.title_ru if lang == "ru" else self.title_uz

    def file_title(self, variant: str) -> str:
        """Heading of the file, in the edition's own language and script."""
        return {LAT: self.title_uz, CYR: self.title_cyr, RU: self.title_ru}[variant]

    def page_url(self, variant: str) -> str:
        """The Lex.uz page of this edition; the same address the file is built from."""
        if variant == RU:
            return f"https://lex.uz/ru/docs/{self.ru_id}"
        if variant == CYR:
            return f"https://lex.uz/docs/{self.uz_id}"
        return f"https://lex.uz/docs/-{self.uz_id}"


# Codes in force, most asked-about first. Each document ID was opened on Lex.uz on 2026-12-14:
# the page shows this code, in this language, with no note that the code lost force.
CODES: tuple[LegalCode, ...] = (
    LegalCode(
        "jk",
        "Jinoyat kodeksi",
        "Уголовный кодекс",
        "Жиноят кодекси",
        111453,
        111457,
    ),
    LegalCode(
        "mjtk",
        "Ma'muriy javobgarlik to'g'risidagi kodeks",
        "Кодекс об административной ответственности",
        "Маъмурий жавобгарлик тўғрисидаги кодекс",
        97664,
        97661,
    ),
    LegalCode(
        "mk",
        "Mehnat kodeksi",
        "Трудовой кодекс",
        "Меҳнат кодекси",
        6257288,
        6257291,
    ),
    LegalCode(
        "fk1",
        "Fuqarolik kodeksi (1-qism)",
        "Гражданский кодекс (часть первая)",
        "Фуқаролик кодекси (1-қисм)",
        111189,
        111181,
    ),
    LegalCode(
        "fk2",
        "Fuqarolik kodeksi (2-qism)",
        "Гражданский кодекс (часть вторая)",
        "Фуқаролик кодекси (2-қисм)",
        180552,
        180550,
    ),
    LegalCode(
        "ok",
        "Oila kodeksi",
        "Семейный кодекс",
        "Оила кодекси",
        104720,
        104723,
    ),
    LegalCode(
        "ujk",
        "Uy-joy kodeksi",
        "Жилищный кодекс",
        "Уй-жой кодекси",
        106136,
        106134,
    ),
    LegalCode(
        "yk",
        "Yer kodeksi",
        "Земельный кодекс",
        "Ер кодекси",
        152653,
        149947,
    ),
    LegalCode(
        "sk",
        "Soliq kodeksi",
        "Налоговый кодекс",
        "Солиқ кодекси",
        4674902,
        4674893,
    ),
    LegalCode(
        "jpk",
        "Jinoyat-protsessual kodeksi",
        "Уголовно-процессуальный кодекс",
        "Жиноят-процессуал кодекси",
        111460,
        111463,
    ),
    LegalCode(
        "jik",
        "Jinoyat-ijroiya kodeksi",
        "Уголовно-исполнительный кодекс",
        "Жиноят-ижроия кодекси",
        163629,
        163627,
    ),
    LegalCode(
        "fpk",
        "Fuqarolik protsessual kodeksi",
        "Гражданский процессуальный кодекс",
        "Фуқаролик процессуал кодекси",
        3517337,
        3517334,
    ),
    LegalCode(
        "ipk",
        "Iqtisodiy protsessual kodeksi",
        "Экономический процессуальный кодекс",
        "Иқтисодий процессуал кодекси",
        3523891,
        3523895,
    ),
    LegalCode(
        "msk",
        "Ma'muriy sud ishlarini yuritish to'g'risidagi kodeks",
        "Кодекс об административном судопроизводстве",
        "Маъмурий суд ишларини юритиш тўғрисидаги кодекс",
        3527353,
        3527365,
    ),
    LegalCode(
        "bjk",
        "Bojxona kodeksi",
        "Таможенный кодекс",
        "Божхона кодекси",
        2876354,
        2876352,
    ),
    LegalCode(
        "bk",
        "Byudjet kodeksi",
        "Бюджетный кодекс",
        "Бюджет кодекси",
        2304138,
        2304140,
    ),
    LegalCode(
        "svk",
        "Saylov kodeksi",
        "Избирательный кодекс",
        "Сайлов кодекси",
        4386848,
        4386846,
    ),
    LegalCode(
        "shk",
        "Shaharsozlik kodeksi",
        "Градостроительный кодекс",
        "Шаҳарсозлик кодекси",
        5307951,
        5307955,
    ),
    LegalCode(
        "hk",
        "Havo kodeksi",
        "Воздушный кодекс",
        "Ҳаво кодекси",
        55594,
        55599,
    ),
    LegalCode(
        "suvk",
        "Suv kodeksi",
        "Водный кодекс",
        "Сув кодекси",
        7655343,
        7658581,
    ),
)


# --- Reading the Lex.uz page -------------------------------------------------------------

HEADING = "heading"  # part, section or chapter heading
ARTICLE = "article"  # "15-modda. ..." / "Статья 15. ..."
TEXT = "text"


@dataclass(frozen=True)
class TextBlock:
    kind: str
    text: str


class CodeTextError(Exception):
    """The Lex.uz page could not be read as the text of the code."""


def _kind(css_class: str) -> str:
    first = css_class.split()[0] if css_class.split() else ""
    if "HEADER" in first or first.startswith("ACT_TITLE"):
        return HEADING
    if "CLAUSE" in first:
        return ARTICLE
    return TEXT


def parse_blocks(page_html: str) -> list[TextBlock]:
    """Every block of the document text in order; editorial notes of Lex.uz are left out."""
    tree = lxml_html.fromstring(page_html)
    blocks: list[TextBlock] = []
    for element in tree.xpath(BLOCK_XPATH):
        css_class = element.get("class") or ""
        if "lx_no_select" in css_class.split():
            continue
        text = block_text(element)
        if text:
            blocks.append(TextBlock(_kind(css_class), text))
    return blocks


_CYRILLIC_RE = re.compile(r"[А-Яа-яЁёЎўҚқҒғҲҳ]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def is_mostly_cyrillic(blocks: list[TextBlock]) -> bool:
    sample = " ".join(b.text for b in blocks[:200])
    return len(_CYRILLIC_RE.findall(sample)) > len(_LATIN_RE.findall(sample))


def to_latin(blocks: list[TextBlock]) -> list[TextBlock]:
    return [TextBlock(b.kind, cyr_to_lat(b.text)) for b in blocks]


# --- The DOCX file -------------------------------------------------------------------------

_NOTE: dict[str, str] = {
    LAT: (
        "Manba: {url}\n"
        "Matn Lex.uz (qonunchilik ma'lumotlari milliy bazasi)dan {date} holatiga olingan. "
        "Hujjatning amaldagi tahririni har doim shu havola orqali tekshiring."
    ),
    CYR: (
        "Манба: {url}\n"
        "Матн Lex.uz (қонунчилик маълумотлари миллий базаси)дан {date} ҳолатига олинган. "
        "Ҳужжатнинг амалдаги таҳририни ҳар доим шу ҳавола орқали текширинг."
    ),
    RU: (
        "Источник: {url}\n"
        "Текст получен с Lex.uz (национальная база данных законодательства) по состоянию на "
        "{date}. Lex.uz может помечать русский текст как перевод; основной текст закона — на "
        "государственном (узбекском) языке. Актуальную редакцию проверяйте по ссылке."
    ),
}
_TRANSLIT_NOTE = (
    "Lex.uz lotin yozuvidagi sahifani bermagani uchun matn kirill yozuvidagi rasmiy matndan "
    "lotin yozuviga o'girildi."
)


def _note_text(variant: str, source_url: str, on: datetime, transliterated: bool) -> str:
    text = _NOTE[variant].format(url=source_url, date=local_date(on))
    if transliterated:
        text += "\n" + _TRANSLIT_NOTE
    return text


def build_code_docx(
    title: str,
    variant: str,
    blocks: list[TextBlock],
    source_url: str,
    on: datetime,
    transliterated: bool = False,
) -> bytes:
    """A DOCX with the code's title, a note on the source and date, then the full text."""
    doc = Document()
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"  # type: ignore[attr-defined]
    normal.font.size = Pt(12)  # type: ignore[attr-defined]

    heading = doc.add_paragraph()
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = heading.add_run(title.upper())
    run.bold = True
    run.font.size = Pt(14)

    note_text = _note_text(variant, source_url, on, transliterated)
    note = doc.add_paragraph()
    note_run = note.add_run(note_text)
    note_run.italic = True
    note_run.font.size = Pt(10)

    for block in blocks:
        paragraph = doc.add_paragraph()
        text_run = paragraph.add_run(block.text)
        if block.kind == HEADING:
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            text_run.bold = True
        elif block.kind == ARTICLE:
            text_run.bold = True

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


# --- The PDF file ------------------------------------------------------------------------------
# Laid out like a printed edition: a framed cover, the source note, a table of contents with
# page numbers (also as PDF bookmarks), then the text with a running head and page numbers.

_PDF_FONT = "DejaVuSans"
_PDF_TEXT_SIZE = 10.5
_PDF_LINE = 5.2  # mm per line of body text

# Cover and contents wording in the edition's own language and script.
_BOOK: dict[str, dict[str, str]] = {
    LAT: {
        "country": "O'ZBEKISTON RESPUBLIKASI",
        "as_of": "Lex.uz ma'lumotlari asosida, {date} holatiga",
        "amended": "barcha o'zgartish va qo'shimchalar bilan",
        "city": "Toshkent",
        "contents": "MUNDARIJA",
    },
    CYR: {
        "country": "ЎЗБЕКИСТОН РЕСПУБЛИКАСИ",
        "as_of": "Lex.uz маълумотлари асосида, {date} ҳолатига",
        "amended": "барча ўзгартиш ва қўшимчалар билан",
        "city": "Тошкент",
        "contents": "МУНДАРИЖА",
    },
    RU: {
        "country": "РЕСПУБЛИКА УЗБЕКИСТАН",
        "as_of": "По данным Lex.uz, по состоянию на {date}",
        "amended": "со всеми изменениями и дополнениями",
        "city": "Ташкент",
        "contents": "СОДЕРЖАНИЕ",
    },
}


class _CodePdf(FPDF):
    running_head = ""

    def header(self) -> None:
        if self.page_no() == 1 or not self.running_head:
            return
        self.set_font(_PDF_FONT, "", 7.5)
        self.set_text_color(110)
        self.set_y(8)
        self.cell(0, 4, self.running_head, align="C")
        self.set_draw_color(170)
        self.line(self.l_margin, 13, self.w - self.r_margin, 13)
        self.set_text_color(0)
        self.set_y(self.t_margin)

    def footer(self) -> None:
        if self.page_no() == 1:
            return
        self.set_y(-12)
        self.set_font(_PDF_FONT, "", 8)
        self.set_text_color(120)
        self.cell(0, 5, str(self.page_no()), align="C")
        self.set_text_color(0)


def _pdf_text(text: str) -> str:
    # Tabs and other control characters have no glyph in the font.
    return "".join(" " if ch == "\t" or (ord(ch) < 32 and ch != "\n") else ch for ch in text)


def _heading_level(text: str) -> int:
    """Parts and sections are set in capitals on Lex.uz; chapters are not."""
    return 1 if any(ch.islower() for ch in text) else 0


def _cover(pdf: _CodePdf, title: str, variant: str, on: datetime) -> None:
    words = _BOOK[variant]
    pdf.add_page()
    pdf.set_draw_color(40)
    pdf.set_line_width(0.8)
    pdf.rect(12, 12, pdf.w - 24, pdf.h - 24)
    pdf.set_line_width(0.3)
    pdf.rect(15, 15, pdf.w - 30, pdf.h - 30)
    width = pdf.w - 50

    pdf.set_xy(25, 45)
    pdf.set_font(_PDF_FONT, "B", 13)
    pdf.multi_cell(width, 7, words["country"], align="C", new_x="LMARGIN", new_y="NEXT")

    pdf.set_xy(25, 105)
    pdf.set_font(_PDF_FONT, "B", 24)
    pdf.multi_cell(width, 12, _pdf_text(title.upper()), align="C", new_x="LMARGIN", new_y="NEXT")

    pdf.set_x(25)
    pdf.ln(10)
    pdf.set_x(25)
    pdf.set_font(_PDF_FONT, "", 11)
    pdf.multi_cell(
        width,
        6,
        words["as_of"].format(date=local_date(on)),
        align="C",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.set_x(25)
    pdf.multi_cell(width, 6, words["amended"], align="C", new_x="LMARGIN", new_y="NEXT")

    day = on.astimezone(TASHKENT_TZ) if on.tzinfo else on
    pdf.set_xy(25, pdf.h - 45)
    pdf.set_font(_PDF_FONT, "B", 12)
    pdf.cell(width, 6, f"{words['city']} — {day:%Y}", align="C")
    pdf.set_line_width(0.2)
    pdf.set_draw_color(0)


def _contents_renderer(heading: str) -> Callable[[FPDF, list[OutlineSection]], None]:
    def render(pdf: FPDF, sections: list[OutlineSection]) -> None:
        pdf.set_font(_PDF_FONT, "B", 13)
        pdf.cell(0, 8, heading, align="C", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
        number_width = 14
        for section in sections:
            indent = 6 * section.level
            pdf.set_font(_PDF_FONT, "B" if section.level == 0 else "", 9)
            pdf.set_x(pdf.l_margin + indent)
            text_width = pdf.w - pdf.l_margin - pdf.r_margin - indent - number_width
            if pdf.will_page_break(4.6 * 2):
                pdf.add_page()
                pdf.set_x(pdf.l_margin + indent)
            link = pdf.add_link(page=section.page_number)
            pdf.multi_cell(
                text_width, 4.6, section.name, align="L", new_x="RIGHT", new_y="LAST", link=link
            )
            pdf.set_font(_PDF_FONT, "", 9)
            pdf.cell(number_width, 4.6, str(section.page_number), align="R", link=link)
            pdf.ln(4.6)
            pdf.ln(0.8)

    return render


def build_code_pdf(
    title: str,
    variant: str,
    blocks: list[TextBlock],
    source_url: str,
    on: datetime,
    transliterated: bool = False,
) -> bytes:
    """The same content as the DOCX, laid out as a book: cover, contents, numbered pages."""
    pdf = _CodePdf(format="A4")
    pdf.set_title(title)
    pdf.set_creator("Yurist bot (Lex.uz)")
    pdf.set_margins(20, 18, 15)
    pdf.set_auto_page_break(True, margin=18)
    pdf.add_font(_PDF_FONT, "", str(FONT_DIR / "DejaVuSans.ttf"))
    pdf.add_font(_PDF_FONT, "B", str(FONT_DIR / "DejaVuSans-Bold.ttf"))

    _cover(pdf, title, variant, on)
    pdf.running_head = _pdf_text(title.upper())

    def paragraph(text: str, style: str, size: float, line: float, align: str) -> None:
        pdf.set_font(_PDF_FONT, style, size)
        pdf.multi_cell(0, line, _pdf_text(text), align=align, new_x="LMARGIN", new_y="NEXT")

    pdf.add_page()
    pdf.set_text_color(90)
    paragraph(_note_text(variant, source_url, on, transliterated), "", 8.5, 4.2, "L")
    pdf.set_text_color(0)

    has_headings = any(block.kind == HEADING for block in blocks)
    if has_headings:
        pdf.add_page()
        pdf.insert_toc_placeholder(
            _contents_renderer(_BOOK[variant]["contents"]), pages=1, allow_extra_pages=True
        )
    pdf.add_page()

    for block in blocks:
        if block.kind == HEADING:
            pdf.ln(2.5)
            if pdf.will_page_break(_PDF_LINE * 3):
                pdf.add_page()
            pdf.start_section(_pdf_text(block.text), _heading_level(block.text), strict=False)
            paragraph(block.text, "B", 11, 5.6, "C")
            pdf.ln(1)
        elif block.kind == ARTICLE:
            pdf.ln(1.5)
            paragraph(block.text, "B", _PDF_TEXT_SIZE, _PDF_LINE, "L")
        else:
            paragraph(block.text, "", _PDF_TEXT_SIZE, _PDF_LINE, "J")
            pdf.ln(1)

    return bytes(pdf.output())


_BUILDERS = {DOCX: build_code_docx, PDF: build_code_pdf}


def file_name(code: LegalCode, variant: str, on: datetime, fmt: str = DOCX) -> str:
    suffix = {LAT: "lotin", CYR: "kirill", RU: "rus"}[variant]
    day = on.astimezone(TASHKENT_TZ) if on.tzinfo else on
    base = safe_filename(f"{code.file_title(variant)} {suffix} {day:%Y-%m-%d}").removesuffix(
        ".docx"
    )
    return f"{base}.{fmt}"


# Raised when the PDF layout changes, so files built with the old layout are not sent again.
_PDF_LAYOUT = 2


def cache_variant(variant: str, fmt: str) -> str:
    """Key of a file in the cache: the edition, plus the format (and layout) when not DOCX."""
    if fmt == DOCX:
        return variant
    return f"{variant}-{fmt}{_PDF_LAYOUT}" if fmt == PDF else f"{variant}-{fmt}"


@dataclass(frozen=True)
class BuiltFile:
    data: bytes
    file_name: str
    source_url: str
    built_at: datetime


async def _fetch(client: httpx.AsyncClient, url: str) -> list[TextBlock]:
    response = await client.get(url)
    response.raise_for_status()
    blocks = await asyncio.to_thread(parse_blocks, response.text)
    if len(blocks) < MIN_BLOCKS:
        raise CodeTextError(f"{url}: only {len(blocks)} text blocks")
    return blocks


async def build_code_file(
    code: LegalCode, variant: str, client: httpx.AsyncClient | None = None, fmt: str = DOCX
) -> BuiltFile:
    """Fetch the edition from Lex.uz now and build its DOCX or PDF.

    For the Latin edition, a page that comes back in Cyrillic (or fails) is replaced by the
    Cyrillic page transliterated, and the file says so.
    """
    own_client = client is None
    http = client or httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT}, timeout=FETCH_TIMEOUT_SECONDS, follow_redirects=True
    )
    try:
        source_url = code.page_url(variant)
        transliterated = False
        if variant == LAT:
            try:
                blocks = await _fetch(http, source_url)
            except (httpx.HTTPError, CodeTextError) as exc:
                logger.warning(
                    "Latin page of %s failed (%s); using the Cyrillic page", code.key, exc
                )
                blocks = await _fetch(http, code.page_url(CYR))
            if is_mostly_cyrillic(blocks):
                blocks = to_latin(blocks)
                transliterated = True
        else:
            blocks = await _fetch(http, source_url)
    finally:
        if own_client:
            await http.aclose()

    built_at = datetime.now(UTC)
    data = await asyncio.to_thread(
        _BUILDERS[fmt],
        code.file_title(variant),
        variant,
        blocks,
        source_url,
        built_at,
        transliterated,
    )
    if len(data) > MAX_FILE_BYTES:
        raise CodeTextError(f"{code.key}/{variant}/{fmt}: file is {len(data)} bytes")
    return BuiltFile(data, file_name(code, variant, built_at, fmt), source_url, built_at)


# --- Cache of sent files ---------------------------------------------------------------------


class CodeFileCache:
    """Telegram file_ids of files already sent, one per code and edition."""

    @staticmethod
    async def get(session: AsyncSession, code_key: str, variant: str) -> LegalCodeFile | None:
        result = await session.execute(
            select(LegalCodeFile)
            .where(LegalCodeFile.code_key == code_key, LegalCodeFile.variant == variant)
            # Another request may have saved a newer file meanwhile
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    @staticmethod
    def is_fresh(row: LegalCodeFile, now: datetime | None = None) -> bool:
        built_at = row.built_at if row.built_at.tzinfo else row.built_at.replace(tzinfo=UTC)
        return (now or datetime.now(UTC)) - built_at < FILE_TTL

    @staticmethod
    async def save(
        session: AsyncSession, code_key: str, variant: str, file_id: str, built: BuiltFile
    ) -> None:
        row = await CodeFileCache.get(session, code_key, variant)
        if row is None:
            row = LegalCodeFile(code_key=code_key, variant=variant)
            session.add(row)
        row.file_id = file_id
        row.file_name = built.file_name
        row.file_size = len(built.data)
        row.built_at = built.built_at
        await session.commit()


_locks: dict[tuple[str, str], asyncio.Lock] = {}


def build_lock(code_key: str, variant: str) -> asyncio.Lock:
    """One build at a time per code and edition, so a rush of taps fetches Lex.uz once."""
    return _locks.setdefault((code_key, variant), asyncio.Lock())


# --- The team's own PDF files ---------------------------------------------------------------

MAX_UPLOAD_BYTES = MAX_FILE_BYTES


def code_by_key(key: str) -> LegalCode | None:
    return next((code for code in CODES if code.key == key), None)


def check_pdf(data: bytes) -> int:
    """Page count of an uploaded PDF; ValueError when it is not a whole, readable PDF."""
    if not data.startswith(b"%PDF"):
        raise ValueError("Fayl PDF emas")
    try:
        pages = len(PdfReader(io.BytesIO(data)).pages)
    except Exception as exc:  # pypdf raises many kinds of errors on a broken file
        raise ValueError("PDF faylni o'qib bo'lmadi, u to'liq yuklanmagan bo'lishi mumkin") from exc
    if pages == 0:
        raise ValueError("PDF faylda sahifa yo'q")
    return pages


class CodeUploads:
    """The team's PDFs: at most one per code and edition."""

    @staticmethod
    async def get(session: AsyncSession, code_key: str, variant: str) -> LegalCodeUpload | None:
        result = await session.execute(
            select(LegalCodeUpload).where(
                LegalCodeUpload.code_key == code_key, LegalCodeUpload.variant == variant
            )
        )
        return result.scalar_one_or_none()

    @staticmethod
    async def data(session: AsyncSession, row: LegalCodeUpload) -> bytes:
        """The file itself, which is not loaded with the row."""
        result = await session.execute(
            select(LegalCodeUpload.file_data).where(LegalCodeUpload.id == row.id)
        )
        return bytes(result.scalar_one())

    @staticmethod
    async def remember_file_id(session: AsyncSession, row: LegalCodeUpload, file_id: str) -> None:
        row.tg_file_id = file_id
        await session.commit()

    @staticmethod
    async def all(session: AsyncSession) -> list[LegalCodeUpload]:
        return list((await session.execute(select(LegalCodeUpload))).scalars())

    @staticmethod
    async def save(
        session: AsyncSession, code_key: str, variant: str, file_name: str, data: bytes
    ) -> LegalCodeUpload:
        row = await CodeUploads.get(session, code_key, variant)
        if row is None:
            row = LegalCodeUpload(code_key=code_key, variant=variant)
            session.add(row)
        row.file_name = file_name
        row.file_size = len(data)
        row.file_data = data
        row.tg_file_id = None  # a new file must be uploaded to Telegram again
        row.uploaded_at = datetime.now(UTC)
        await session.commit()
        return row

    @staticmethod
    async def delete(session: AsyncSession, code_key: str, variant: str) -> bool:
        row = await CodeUploads.get(session, code_key, variant)
        if row is None:
            return False
        await session.delete(row)
        await session.commit()
        return True

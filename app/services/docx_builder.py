"""Render a drafted legal document as a .docx file."""

import io
import re

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt

_MAX_FILENAME_LEN = 60


def safe_filename(title: str, ext: str = "docx") -> str:
    """Turn a document title into a short, filesystem-safe file name."""
    base = re.sub(r"[^\w\s-]", "", title, flags=re.UNICODE).strip()
    base = re.sub(r"\s+", "_", base)[:_MAX_FILENAME_LEN] or "hujjat"
    return f"{base}.{ext}"


def build_docx(title: str, body: str) -> bytes:
    """Build a DOCX with a centered bold title and one paragraph per body block."""
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"  # type: ignore[attr-defined]
    style.font.size = Pt(12)  # type: ignore[attr-defined]

    heading = doc.add_paragraph()
    heading.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = heading.add_run(title.strip().upper())
    run.bold = True
    run.font.size = Pt(14)

    for block in re.split(r"\n\s*\n", body.strip()):
        text = block.strip()
        if not text:
            continue
        paragraph = doc.add_paragraph()
        lines = text.splitlines()
        for idx, line in enumerate(lines):
            paragraph.add_run(line.strip())
            if idx < len(lines) - 1:
                paragraph.add_run().add_break()

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()

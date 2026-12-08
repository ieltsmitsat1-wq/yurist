"""Remove "AI tells" from LLM replies so they read like a lawyer typing in Telegram.

Applied to every legal answer after generation. It only removes or simplifies
form (markdown, list markers, stock AI phrases, officialese); it never changes
legal substance such as article numbers, terms or amounts.
"""

import re
from typing import Final

# Markdown emphasis and headings: **x**, __x__, *x*, _x_ (only around words), # Title
_BOLD_RE: Final = re.compile(r"(\*\*|__)(.+?)\1", re.DOTALL)
_ITALIC_RE: Final = re.compile(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])")
_HEADING_RE: Final = re.compile(r"^\s{0,3}#{1,6}\s*", re.MULTILINE)
_LIST_MARKER_RE: Final = re.compile(r"^\s*(?:[-*•▪◦]|\d{1,2}[.)])\s+", re.MULTILINE)
_EM_DASH_RE: Final = re.compile(r"\s*[—–]\s*")
_MULTI_SPACE_RE: Final = re.compile(r"[ \t]{2,}")
_MULTI_NEWLINE_RE: Final = re.compile(r"\n{3,}")

# Stock chatbot openers, matched at the very start of the reply.
_OPENERS: Final = re.compile(
    r"^(?:"
    r"hurmatli\s+(?:mijoz|fuqaro|foydalanuvchi)[,!.]?"
    r"|(?:ajoyib|yaxshi|juda\s+yaxshi|ajoyib\s+va\s+muhim|muhim)\s+savol[!.,]?"
    r"|savolingiz\s+uchun\s+rahmat[!.,]?"
    r"|albatta[!.,]"
    r"|уважаемый\s+(?:клиент|пользователь)[,!.]?"
    r"|(?:отличный|хороший|прекрасный)\s+вопрос[!.,]?"
    r"|спасибо\s+за\s+(?:ваш\s+)?вопрос[!.,]?"
    r"|конечно[!.,]"
    r")\s*",
    re.IGNORECASE,
)

# Stock chatbot closers: whole sentences at the end of the reply.
_CLOSERS: Final = re.compile(
    r"\s*(?:"
    r"umid\s+qilamanki,?\s+[^.!?\n]*(?:yordam|foydali)[^.!?\n]*[.!]"
    r"|yana\s+savollaringiz\s+bo'lsa,?\s+[^.!?\n]*[.!]"
    r"|надеюсь,?\s+[^.!?\n]*(?:помо|полез)[^.!?\n]*[.!]"
    r"|если\s+у\s+вас\s+(?:остались|будут|есть)\s+(?:ещё\s+|еще\s+)?вопросы,?\s+[^.!?\n]*[.!]"
    r")\s*$",
    re.IGNORECASE,
)

# Officialese → how a lawyer actually says it in chat.
_PHRASES: Final[list[tuple[re.Pattern[str], str]]] = [
    (re.compile(r"\bO'zbekiston\s+Respublikasi(?:ning)?\s+(?=[\w'-]+\s+kodeks)", re.IGNORECASE), ""),
    (re.compile(r"\bРеспублики\s+Узбекистан\s*(?=[,.;)])", re.IGNORECASE), ""),
    (re.compile(r"\b(kodeks\w*|qonun\w*|moddas\w*)\s+muvofiq\b", re.IGNORECASE), r"\1 ko'ra"),
    (re.compile(r"\bushbu\s+holatda\b", re.IGNORECASE), "bu holatda"),
    (re.compile(r"\bamalga\s+oshiriladi\b", re.IGNORECASE), "qilinadi"),
    (re.compile(r"\bmurojaat\s+etishingiz\s+lozim\b", re.IGNORECASE), "murojaat qilishingiz kerak"),
    (re.compile(r"\bbelgilangan\s+tartibda\s+", re.IGNORECASE), ""),
    (re.compile(r"\bв\s+установленном\s+порядке\s*", re.IGNORECASE), ""),
    (re.compile(r"\bвам\s+надлежит\b", re.IGNORECASE), "вам нужно"),
    (re.compile(r"\bосуществляется\b", re.IGNORECASE), "проводится"),
]


def _join_list_lines(text: str) -> str:
    """Turn list items into plain sentences on their own lines (no bullets/numbers)."""
    lines = []
    for line in text.split("\n"):
        stripped = _LIST_MARKER_RE.sub("", line).strip()
        if stripped and stripped[-1] not in ".!?:;":
            stripped += "."
        lines.append(stripped if line.strip() else "")
    return "\n".join(lines)


def humanize_reply(text: str) -> str:
    """Strip markdown, list formatting and stock AI phrases from an LLM reply."""
    if not text:
        return text

    out = _BOLD_RE.sub(r"\2", text)
    out = _ITALIC_RE.sub(r"\1", out)
    out = _HEADING_RE.sub("", out)
    if _LIST_MARKER_RE.search(out):
        out = _join_list_lines(out)

    out = _OPENERS.sub("", out.strip())
    out = _CLOSERS.sub("", out)
    for pattern, replacement in _PHRASES:
        out = pattern.sub(replacement, out)

    # Em/en dashes are a strong "written by AI" signal in Uzbek/Russian chat.
    out = _EM_DASH_RE.sub(" - ", out)
    out = _MULTI_SPACE_RE.sub(" ", out)
    out = _MULTI_NEWLINE_RE.sub("\n\n", out).strip()

    if out and out[0].islower():
        out = out[0].upper() + out[1:]
    return out or text

"""Uzbek Cyrillic -> Uzbek Latin transliteration (official 1995 alphabet rules)."""

_VOWELS = set("аеёиоуэюяўАЕЁИОУЭЮЯЎ")

_MAP: dict[str, str] = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "ж": "j", "з": "z", "и": "i",
    "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r",
    "с": "s", "т": "t", "у": "u", "ф": "f", "х": "x", "ч": "ch", "ш": "sh", "щ": "sh",
    "ъ": "'", "ь": "", "ы": "i", "э": "e", "ю": "yu", "я": "ya", "ё": "yo", "ў": "o'",
    "қ": "q", "ғ": "g'", "ҳ": "h",
}


def _convert(ch: str, prev: str) -> str:
    lower = ch.lower()
    if lower == "е":
        latin = "ye" if (not prev or not prev.isalpha() or prev in _VOWELS or prev in "ъьЪЬ") else "e"
    elif lower == "ц":
        latin = "ts" if prev in _VOWELS else "s"
    elif lower in _MAP:
        latin = _MAP[lower]
    else:
        return ch
    if ch.isupper() and latin:
        return latin[0].upper() + latin[1:]
    return latin


def cyr_to_lat(text: str) -> str:
    """Transliterate Uzbek Cyrillic text; Latin letters, digits and punctuation pass through."""
    out: list[str] = []
    prev = ""
    for ch in text:
        out.append(_convert(ch, prev))
        prev = ch
    result = "".join(out)
    # Fully upper-case words ("ШАРТНОМА") should stay fully upper-case ("SHARTNOMA").
    return " ".join(w.upper() if _is_upper_word(w, src) else w
                    for w, src in zip(result.split(" "), text.split(" "), strict=False))


def _is_upper_word(latin: str, source: str) -> bool:
    letters = [c for c in source if c.isalpha()]
    return len(letters) > 1 and all(c.isupper() for c in letters) and latin != latin.upper()

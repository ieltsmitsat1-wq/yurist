"""Detect questions about the lawyer's own name or private life.

Shared by the Telegram (public + business) and Instagram channels so every
channel refuses the same personal questions and lets the same legal ones through.

Design rules (to avoid refusing real legal questions):
- Only second-person phrasings count ("yoshingiz", "uylanganmisiz", "сколько вам лет"),
  never bare topic words ("farzand", "дети", "сколько лет", "how old").
- Any legal-topic marker (aliment, sud, развод, срок, divorce, ...) vetoes the match:
  a message that mentions a legal topic goes to the AI, which still follows the
  persona prompt for any personal part.
- Long messages are real case descriptions, not small talk.
"""

import re

# Apostrophe variants used in Uzbek Latin (o'zbek, oʻzbek, o`zbek ...) are stripped
# before matching, so patterns below are written without apostrophes.
_APOSTROPHES_RE = re.compile(r"['`ʻʼ’‘]")
_NON_WORD_RE = re.compile(r"[^\w\s-]")

_MAX_PERSONAL_WORDS = 15
_MAX_SHORT_WORDS = 6


def _normalize(text: str) -> str:
    """Lowercase, drop apostrophes, replace punctuation with spaces, squeeze spaces."""
    q = _APOSTROPHES_RE.sub("", text.lower())
    q = _NON_WORD_RE.sub(" ", q)
    return " ".join(q.split())


def _phrase_regex(phrases: list[str], whole_word: bool) -> re.Pattern[str]:
    """Build one regex matching any phrase at a word start (and end, if whole_word)."""
    body = "|".join(re.escape(p) for p in sorted(phrases, key=len, reverse=True))
    tail = r"(?!\w)" if whole_word else ""
    return re.compile(rf"(?<!\w)(?:{body}){tail}")


# Word stems that mean the message is about a legal matter.
_LEGAL_MARKERS = _phrase_regex(
    [
        # Uzbek (Latin)
        "aliment", "nikoh", "ajras", "sud", "jinoyat", "qamo", "jarima", "pensiya",
        "nafaqa", "mehnat", "ishdan", "meros", "vasiy", "shartnoma", "kodeks", "modda",
        "qonun", "ariza", "davo", "shikoyat", "prokuratura", "militsiya", "politsiya",
        "ichki ishlar", "soliq", "kredit", "qarz", "mulk", "kvartira", "uy-joy",
        "propiska", "fuqarolik", "viza", "notarius", "ishonchnoma", "huquq",
        # Uzbek (Cyrillic)
        "никоҳ", "ажраш", "жиноят", "жарима", "мерос", "шартнома", "қарз", "қонун",
        "ҳуқуқ", "суд", "алимент", "пенсия",
        # Russian
        "развод", "брак", "закон", "стать", "срок", "наказан", "штраф", "пенси",
        "наследств", "договор", "иск", "кодекс", "кредит", "долг", "налог", "опек",
        "увольн", "полиц", "прав",
        # English
        "divorce", "court", "law", "alimony", "custody", "sentence", "contract",
        "lawsuit", "fine", "pension", "inherit",
    ],
    whole_word=False,
)

_NAME_PHRASES = _phrase_regex(
    [
        # Uzbek
        "ismingiz", "isming", "ismiz", "sizni kim deb", "kim deb chaqir",
        "otangizning ismi", "sharifingiz", "kimsiz", "kimsan",
        # Uzbek (Cyrillic)
        "исмингиз", "исминг", "кимсиз",
        # Russian
        "как вас зовут", "как тебя зовут", "ваше имя", "твое имя", "твоё имя",
        "как к вам обращаться",
        # English
        "what is your name", "whats your name", "who are you", "who are u", "who r u",
        "your name", "who is this",
    ],
    whole_word=False,
)

# Short phrases that must be whole words ("kim u" must not match "kim uchun").
_NAME_WHOLE_WORDS = _phrase_regex(
    ["kim bu", "kim siz", "kim san", "kim u", "кто вы", "кто ты", "кто это"],
    whole_word=True,
)

# Second-person questions about the lawyer's private life. Matched at a word start,
# so suffixes are allowed ("oilangizda", "farzandlaringiz bormi").
_PERSONAL_PHRASES = _phrase_regex(
    [
        # Bio
        "ozingiz haqingizda", "haqingizda gapiring", "haqingizda malumot",
        "tarjimai holingiz", "biografiyangiz",
        # Age / birth year
        "necha yoshsiz", "nechchi yoshsiz", "nechi yoshsiz", "necha yoshdasiz",
        "nechchi yoshdasiz", "nechi yoshdasiz", "necha yoshdasan", "yoshingiz",
        "yoshing nech", "yoshiz nech", "nechanchi yilsiz", "nechanchi yilsan",
        "nechinchi yilsiz", "qaysi yilsiz", "qaysi yilsan", "tugilgan yilingiz",
        "qachon tugilgansiz", "qachon tugilgansan",
        # Origin / residence
        "qayerdansiz", "qattansiz", "qayerliksiz", "qayerdansan", "qayerda yashaysiz",
        "qayerda turasiz", "qayerda yashaysan", "kim bilan yashaysiz",
        # Family
        "uylanganmisiz", "uylanganmisan", "oilalimisiz", "oilangiz", "turmush qurganmisiz",
        "erga tekkanmisiz", "farzandlaringiz", "farzandingiz", "bolalaringiz",
        "shaxsiy hayotingiz", "shaxsiy malumotlaringiz",
        # Complaints about the refusal itself ("nega yoshingni so'rasam ...")
        "nimaga yoshing", "nega yoshing", "yoshimni sorasam", "yoshingizni sorasam",
        "shaxsiy savol berdim", "shaxsiy savolimga",
        # Uzbek (Cyrillic)
        "ёшингиз", "неча ёшдасиз", "неча ёшсиз", "қаердансиз", "уйланганмисиз",
        "оилангиз", "фарзандларингиз",
        # Russian
        "расскажи о себе", "расскажите о себе", "сколько вам лет", "сколько тебе лет",
        "ваш возраст", "твой возраст", "какого вы года", "вы какого года",
        "какого ты года", "когда вы родились", "когда ты родился", "откуда вы родом",
        "вы откуда", "ты откуда", "где вы живете", "где вы живёте", "где ты живешь",
        "где ты живёшь", "вы женаты", "ты женат", "вы замужем", "ты замужем",
        "у вас есть дети", "у тебя есть дети", "у вас есть семья", "у тебя есть семья",
        "ваша семья", "ваша личная жизнь", "твоя личная жизнь",
        # English
        "how old are you", "how old are u", "how old r u", "what is your age",
        "whats your age", "when were you born", "tell me about yourself",
        "where are you from", "where do you live", "are you married",
        "do you have a family", "do you have children", "do you have kids",
    ],
    whole_word=False,
)

# Very short follow-ups that are personal only when they are the whole message.
_SHORT_ONLY_PHRASES = _phrase_regex(
    ["откуда вы", "откуда ты", "yoshiz", "yoshing", "yilingiz", "yilsiz", "yilsan"],
    whole_word=True,
)


def has_legal_context(text: str) -> bool:
    """Return True if the message mentions a legal topic."""
    return bool(_LEGAL_MARKERS.search(_normalize(text)))


def is_name_inquiry(text: str) -> bool:
    """Check if the user is asking for the lawyer's name or who they are."""
    q = _normalize(text)
    if not q or has_legal_context(q):
        return False
    if len(q.split()) > _MAX_PERSONAL_WORDS:
        return False
    return bool(_NAME_PHRASES.search(q) or _NAME_WHOLE_WORDS.search(q))


def is_personal_identity_inquiry(text: str) -> bool:
    """Check if the user is asking about the lawyer's private life (age, family, residence)."""
    if is_name_inquiry(text):
        return False

    q = _normalize(text)
    if not q or has_legal_context(q):
        return False

    word_count = len(q.split())
    if word_count > _MAX_PERSONAL_WORDS:
        return False
    if _PERSONAL_PHRASES.search(q):
        return True
    return word_count <= _MAX_SHORT_WORDS and bool(_SHORT_ONLY_PHRASES.search(q))

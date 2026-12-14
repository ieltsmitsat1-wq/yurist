"""Main-menu sections of the bot and which of them clients may see.

Admins switch sections on and off in the admin panel (stored in ``bot_menu_sections``).
A switched-off section is hidden from clients only: lawyers and admins keep the full menu,
so the team can keep testing a section before it is released.

The process keeps a snapshot of the switches and of the team's Telegram IDs; the bot's
middleware refreshes it, and ``viewer_is_team`` says whose update is being handled.
"""

import time
from contextvars import ContextVar
from dataclasses import dataclass

MENU_QUESTION = {"uz": "💬 Yuridik savol berish", "ru": "💬 Задать правовой вопрос"}
MENU_CASE = {"uz": "🧭 Mening ishim", "ru": "🧭 Моё дело"}
MENU_AUDIT = {"uz": "📑 Hujjat auditi", "ru": "📑 Аудит документа"}
MENU_LAWYER = {"uz": "👤 Huquqshunosga murojaat", "ru": "👤 Обратиться к юристу"}
MENU_DRAFT = {"uz": "📝 Hujjat tayyorlash", "ru": "📝 Составить документ"}
MENU_PRE_COURT = {"uz": "✉️ Talabnoma (suddan oldin)", "ru": "✉️ Претензия (до суда)"}
MENU_CALC = {"uz": "🧮 Kalkulyatorlar", "ru": "🧮 Калькуляторы"}
MENU_FINES = {"uz": "🚦 Jarimalar", "ru": "🚦 Штрафы"}
MENU_SERVICES = {"uz": "💼 Xizmatlar va Narxlar", "ru": "💼 Услуги и Цены"}
MENU_MY_DOCS = {"uz": "🗂 Mening hujjatlarim", "ru": "🗂 Мои документы"}
MENU_CASE_STATUS = {"uz": "📂 Ishim holati", "ru": "📂 Статус моего дела"}
MENU_HELPLINES = {"uz": "📞 Ishonch telefon raqamlari", "ru": "📞 Телефоны доверия"}
MENU_SOCIAL_HELP = {"uz": "🤝 Ijtimoiy yordam", "ru": "🤝 Социальная помощь"}
MENU_SOS = {"uz": "🆘 Favqulodda yordam (SOS)", "ru": "🆘 Экстренная помощь (SOS)"}
MENU_QUIZ = {"uz": "🎓 Huquqiy testlar", "ru": "🎓 Правовые тесты"}
MENU_REFERRAL = {"uz": "👥 Taklif qilish (+1 savol)", "ru": "👥 Пригласить (+1 вопрос)"}
MENU_COURTS = {"uz": "⚖️ Sudlar", "ru": "⚖️ Суды"}
MENU_CODES = {"uz": "📚 Kodekslar", "ru": "📚 Кодексы"}
MENU_TEMPLATES = {"uz": "📄 Ariza namunalari", "ru": "📄 Образцы заявлений"}
MENU_SETTINGS = {"uz": "⚙️ Sozlamalar", "ru": "⚙️ Настройки"}

COMING_SOON = {
    "uz": "⏳ Bu bo'lim tez orada ishga tushadi. Hozircha menyudagi boshqa bo'limlardan foydalaning.",
    "ru": "⏳ Этот раздел скоро заработает. Пока воспользуйтесь другими разделами меню.",
}


@dataclass(frozen=True)
class MenuSection:
    """One main-menu button, the slash commands that open the same section, and its default switch."""

    key: str
    buttons: dict[str, str]
    commands: tuple[str, ...] = ()
    default_enabled: bool = True


# Menu order. Defaults are the first public release: only these sections are open to clients.
SECTIONS: tuple[MenuSection, ...] = (
    MenuSection("question", MENU_QUESTION),
    # Off until the team has tested it
    MenuSection("case", MENU_CASE, ("ishim",), default_enabled=False),
    MenuSection("audit", MENU_AUDIT, default_enabled=False),
    MenuSection("lawyer", MENU_LAWYER, ("murojaat",), default_enabled=False),
    MenuSection("draft", MENU_DRAFT, ("hujjat",)),
    MenuSection("pre_court", MENU_PRE_COURT, ("talabnoma",), default_enabled=False),
    # Off until the admin panel has templates in it
    MenuSection("templates", MENU_TEMPLATES, ("namunalar",), default_enabled=False),
    MenuSection("fines", MENU_FINES, ("jarima",), default_enabled=False),
    MenuSection("calc", MENU_CALC, ("kalkulyator",), default_enabled=False),
    MenuSection("services", MENU_SERVICES, ("xizmatlar",)),
    MenuSection("my_docs", MENU_MY_DOCS, ("hujjatlarim",)),
    # Mini App with the client's own case from the CRM; off until the team has tested it
    MenuSection("case_status", MENU_CASE_STATUS, ("holat",), default_enabled=False),
    MenuSection("helplines", MENU_HELPLINES),
    # State help for women, girls and youth (official sources); off until the team has checked it
    MenuSection("social_help", MENU_SOCIAL_HELP, ("ijtimoiy",), default_enabled=False),
    MenuSection("sos", MENU_SOS, default_enabled=False),
    MenuSection("quiz", MENU_QUIZ, ("test", "reyting", "taxallus", "duel", "mock"), default_enabled=False),
    MenuSection("referral", MENU_REFERRAL),
    MenuSection("courts", MENU_COURTS),
    # Codes from Lex.uz with DOCX files; off until the team has tried the files in the live bot
    MenuSection("codes", MENU_CODES, ("kodeks", "kodekslar"), default_enabled=False),
    MenuSection("settings", MENU_SETTINGS, default_enabled=False),
)
SECTIONS_BY_KEY: dict[str, MenuSection] = {s.key: s for s in SECTIONS}
_SECTION_BY_BUTTON: dict[str, MenuSection] = {text: s for s in SECTIONS for text in s.buttons.values()}
_SECTION_BY_COMMAND: dict[str, MenuSection] = {cmd: s for s in SECTIONS for cmd in s.commands}

SNAPSHOT_TTL_SECONDS = 60.0

_enabled: dict[str, bool] = {s.key: s.default_enabled for s in SECTIONS}
_team_ids: frozenset[int] = frozenset()
_loaded_at: float = 0.0

# True while handling an update from a lawyer or admin (set by MenuGateMiddleware).
viewer_is_team: ContextVar[bool] = ContextVar("viewer_is_team", default=False)


def apply_snapshot(enabled: dict[str, bool], team_ids: set[int]) -> None:
    """Replace the in-process snapshot of section switches and team IDs."""
    global _enabled, _team_ids, _loaded_at
    _enabled = {s.key: enabled.get(s.key, s.default_enabled) for s in SECTIONS}
    _team_ids = frozenset(team_ids)
    _loaded_at = time.monotonic()


def snapshot_is_stale() -> bool:
    """True when the snapshot was never loaded or is older than the TTL."""
    return _loaded_at == 0.0 or time.monotonic() - _loaded_at > SNAPSHOT_TTL_SECONDS


def team_member_ids() -> frozenset[int]:
    """Telegram IDs of active lawyers and admins (per the last snapshot)."""
    return _team_ids


def is_team_member(telegram_id: int) -> bool:
    """True for active lawyers and admins (per the last snapshot)."""
    return telegram_id in _team_ids


def is_open_to_clients(key: str) -> bool:
    """Whether the section is switched on for clients."""
    return _enabled.get(key, True)


def is_visible(key: str) -> bool:
    """Whether the section is shown to whoever the current update comes from."""
    return viewer_is_team.get() or is_open_to_clients(key)


def section_for_text(text: str | None) -> MenuSection | None:
    """The section a menu button or slash command (``/cmd``, ``/cmd@bot args``) opens, if any."""
    if not text:
        return None
    if text.startswith("/"):
        command = text[1:].split(maxsplit=1)[0].split("@", 1)[0].lower() if len(text) > 1 else ""
        return _SECTION_BY_COMMAND.get(command)
    return _SECTION_BY_BUTTON.get(text)


def is_command_open_to_clients(command: str) -> bool:
    """False for slash commands of sections switched off for clients."""
    section = _SECTION_BY_COMMAND.get(command)
    return section is None or is_open_to_clients(section.key)

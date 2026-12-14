"""«🤝 Ijtimoiy yordam» section: state help for women and girls, and for youth.

Navigation is one message edited in place, with list indexes in the callback data:
``sh:home``, ``sh:g:<group>``, ``sh:p:<group>:<program>``. Content lives in
``app.services.social_help``.
"""

import html
from contextlib import suppress
from functools import partial

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot.menu_sections import MENU_QUESTION, MENU_SOCIAL_HELP
from app.db.models.user import User
from app.services import social_help as sh

# Telegram HTML needs only <, > and & escaped; keeping apostrophes readable (o'zbek).
_esc = partial(html.escape, quote=False)

router = Router(name="social_help_router")
router.message.filter(F.chat.type == "private")

TEXTS: dict[str, dict[str, str]] = {
    "home": {
        "uz": "🤝 <b>Ijtimoiy yordam</b>\n\n"
        "Davlat tomonidan beriladigan yordam va imtiyozlar. Kim uchun ekanini tanlang:",
        "ru": "🤝 <b>Социальная помощь</b>\n\nГосударственная помощь и льготы. Выберите, для кого:",
    },
    "pick": {"uz": "Kerakli yordamni tanlang:", "ru": "Выберите вид помощи:"},
    "who": {"uz": "👤 <b>Kimga:</b>", "ru": "👤 <b>Кому:</b>"},
    "gives": {"uz": "🎁 <b>Nima beriladi:</b>", "ru": "🎁 <b>Что даётся:</b>"},
    "how": {"uz": "📝 <b>Qanday murojaat qilinadi:</b>", "ru": "📝 <b>Как обратиться:</b>"},
    "checked": {
        "uz": "🔎 Ma'lumot rasmiy manbalardan {date} holatiga ko'ra olingan. Shartlar o'zgarishi mumkin — "
        "murojaatdan oldin rasmiy sahifani tekshiring.",
        "ru": "🔎 Данные взяты из официальных источников на {date}. Условия могут меняться — перед "
        "обращением проверьте официальную страницу.",
    },
    "ask": {
        "uz": "💬 Savolingiz bo'lsa, «{button}» bo'limida yozing.",
        "ru": "💬 Если есть вопрос, напишите в разделе «{button}».",
    },
    "sources": {"uz": "📎 <b>Manbalar:</b>", "ru": "📎 <b>Источники:</b>"},
    "source_btn": {"uz": "🌐 {n}-manba", "ru": "🌐 Источник {n}"},
    "back": {"uz": "🔙 Orqaga", "ru": "🔙 Назад"},
    "stale": {"uz": "Ro'yxat yangilandi, qaytadan tanlang.", "ru": "Список обновился, выберите заново."},
}


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _source_lines(sources: tuple[sh.Source, ...], lang: str) -> list[str]:
    """Numbered, clickable list of a screen's official sources."""
    if not sources:
        return []
    return [
        TEXTS["sources"][lang],
        *(
            f'{n}. <a href="{html.escape(s.url)}">{_esc(s.label[lang])}</a>'
            for n, s in enumerate(sources, start=1)
        ),
    ]


def _source_buttons(sources: tuple[sh.Source, ...], lang: str) -> list[list[InlineKeyboardButton]]:
    """One URL button per source, two to a row."""
    buttons = [
        InlineKeyboardButton(text=TEXTS["source_btn"][lang].format(n=n), url=s.url)
        for n, s in enumerate(sources, start=1)
    ]
    return [buttons[i : i + 2] for i in range(0, len(buttons), 2)]


def home_view(lang: str) -> tuple[str, InlineKeyboardMarkup]:
    """The section's first screen: one button per group."""
    rows = [[_btn(g.title[lang], f"sh:g:{gi}")] for gi, g in enumerate(sh.GROUPS)]
    return TEXTS["home"][lang], InlineKeyboardMarkup(inline_keyboard=rows)


def group_view(gi: int, lang: str) -> tuple[str, InlineKeyboardMarkup] | None:
    """A group's programs, or None for an unknown index."""
    if not 0 <= gi < len(sh.GROUPS):
        return None
    group = sh.GROUPS[gi]
    rows = [[_btn(p.title[lang], f"sh:p:{gi}:{pi}")] for pi, p in enumerate(group.programs)]
    rows.append([_btn(TEXTS["back"][lang], "sh:home")])
    parts = [f"<b>{_esc(group.title[lang])}</b>", "", _esc(group.intro[lang])]
    if group.sources:
        parts += ["", *_source_lines(group.sources, lang)]
    parts += ["", TEXTS["pick"][lang]]
    text = "\n".join(parts)
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


def program_view(gi: int, pi: int, lang: str) -> tuple[str, InlineKeyboardMarkup] | None:
    """One program's card with all its official sources, or None for unknown indexes."""
    if not 0 <= gi < len(sh.GROUPS) or not 0 <= pi < len(sh.GROUPS[gi].programs):
        return None
    p = sh.GROUPS[gi].programs[pi]
    lines = [
        f"<b>{_esc(p.title[lang])}</b>",
        "",
        TEXTS["who"][lang],
        _esc(p.who[lang]),
        "",
        TEXTS["gives"][lang],
        *(f"• {_esc(item)}" for item in p.gives[lang]),
        "",
        TEXTS["how"][lang],
        _esc(p.how[lang]),
        "",
        *_source_lines(p.sources, lang),
        "",
        f"<i>{TEXTS['checked'][lang].format(date=sh.CHECKED_ON)}</i>",
        TEXTS["ask"][lang].format(button=MENU_QUESTION[lang]),
    ]
    rows = [*_source_buttons(p.sources, lang), [_btn(TEXTS["back"][lang], f"sh:g:{gi}")]]
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


def view_for(data: str, lang: str) -> tuple[str, InlineKeyboardMarkup] | None:
    """The screen a callback asks for, or None when its data is unknown or out of range."""
    parts = data.split(":")
    if len(parts) < 2 or parts[0] != "sh" or not all(p.isdigit() for p in parts[2:]):
        return None
    nums = [int(p) for p in parts[2:]]
    if parts[1] == "home" and not nums:
        return home_view(lang)
    if parts[1] == "g" and len(nums) == 1:
        return group_view(nums[0], lang)
    if parts[1] == "p" and len(nums) == 2:
        return program_view(nums[0], nums[1], lang)
    return None


@router.message(Command("ijtimoiy"))
@router.message(F.text.in_(set(MENU_SOCIAL_HELP.values())))
async def handle_social_help_menu(message: Message, user: User | None = None) -> None:
    text, kb = home_view(_lang(user))
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("sh:"))
async def cb_social_help(callback: CallbackQuery, user: User | None = None) -> None:
    message = callback.message
    lang = _lang(user)
    if not isinstance(message, Message):
        await callback.answer()
        return
    view = view_for(callback.data or "", lang)
    if view is None:
        await callback.answer(TEXTS["stale"][lang], show_alert=True)
        view = home_view(lang)
    else:
        await callback.answer()
    with suppress(TelegramBadRequest):  # "message is not modified" on a double tap
        await message.edit_text(view[0], reply_markup=view[1], disable_web_page_preview=True)

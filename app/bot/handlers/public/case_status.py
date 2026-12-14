"""«📂 Ishim holati»: opens the Mini App where a client sees their own case.

Where Mini Apps cannot open (no public https address, or not a private chat), the bot answers
in the chat with the client's open cases and their next dates instead.
"""

import html
import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, Message, WebAppInfo
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.menu_sections import MENU_CASE_STATUS
from app.core.config import settings
from app.db.models.user import User
from app.services import case_status_service as cs

logger = logging.getLogger(__name__)

WEBAPP_PATH = "/webapp/case-status"

router = Router(name="case_status_router")
router.message.filter(F.chat.type == "private")

TEXTS: dict[str, dict[str, str]] = {
    "intro": {
        "uz": "📂 <b>Ishim holati</b>\n\nIshingiz bosqichi, keyingi sud sanasi, murojaatlaringiz, "
        "to'lovlaringiz va hujjatlaringizni bir oynada ko'ring.",
        "ru": "📂 <b>Статус моего дела</b>\n\nЭтап дела, дата следующего заседания, обращения, "
        "оплаты и документы в одном окне.",
    },
    "open": {"uz": "📂 Ochish", "ru": "📂 Открыть"},
    "chat_title": {"uz": "📂 <b>Ochiq ishlaringiz</b>", "ru": "📂 <b>Ваши открытые дела</b>"},
    "none": {
        "uz": "Hozircha ochiq ishingiz yo'q. Huquqshunos ishingizni ochgach, uning holati shu yerda ko'rinadi.",
        "ru": "Открытых дел пока нет. Когда юрист откроет ваше дело, его статус появится здесь.",
    },
    "next": {"uz": "Keyingi sana", "ru": "Следующая дата"},
    "case_no": {"uz": "Ish №{n}", "ru": "Дело №{n}"},
}


def tr(key: str, lang: str, **kwargs: object) -> str:
    text = TEXTS[key]["ru" if lang == "ru" else "uz"]
    return text.format(**kwargs) if kwargs else text


def case_status_url() -> str:
    """Address of the Mini App, or "" when the server has no public https address."""
    base = settings.webapp_base_url
    return f"{base}{WEBAPP_PATH}" if base else ""


def entry_kb(url: str, lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=tr("open", lang), web_app=WebAppInfo(url=url))]]
    )


async def chat_summary(session: AsyncSession, user: User, lang: str) -> str:
    """Open cases as a chat message, for where the Mini App cannot open."""
    matters = await cs.open_matters(session, user)
    if not matters:
        return tr("none", lang)
    lines = [tr("chat_title", lang)]
    for matter in matters[:10]:
        parts = [f"\n⚖️ <b>{html.escape(matter.title)}</b>"]
        details = []
        if matter.case_number:
            details.append(tr("case_no", lang, n=html.escape(matter.case_number)))
        if matter.court:
            details.append(html.escape(matter.court))
        if details:
            parts.append(" · ".join(details))
        when = cs.format_local(matter.next_date)
        if when:
            label = html.escape(matter.next_date_label or tr("next", lang))
            parts.append(f"📅 {label}: <b>{when}</b>")
        lines.append("\n".join(parts))
    return "\n".join(lines)


@router.message(Command("holat"))
@router.message(F.text.in_(set(MENU_CASE_STATUS.values())))
async def handle_case_status(message: Message, session: AsyncSession, user: User | None = None) -> None:
    if not user:
        return
    lang = cs.client_lang(user)
    url = case_status_url()
    if url:
        await message.answer(tr("intro", lang), reply_markup=entry_kb(url, lang))
        return
    await message.answer(await chat_summary(session, user, lang))

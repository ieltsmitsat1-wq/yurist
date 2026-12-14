"""Public helpline handlers with reply button catalogs and navigation."""

import html
import logging

from aiogram import F, Router
from aiogram.types import Message
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.keyboards import helplines_categories_reply_kb, main_menu_kb
from app.db.models.helpline import Helpline
from app.db.models.user import User
from app.services.helpline_catalog import QUICK_NUMBERS
from app.services.helpline_service import HelplineService, split_phone_numbers

logger = logging.getLogger(__name__)

router = Router(name="helplines_router")
router.message.filter(F.chat.type == "private")

_TEXTS: dict[str, dict[str, str]] = {
    "title": {"uz": "📞 <b>Ishonch telefonlari</b>", "ru": "📞 <b>Телефоны доверия</b>"},
    "quick": {"uz": "<b>Eng kerakli raqamlar:</b>", "ru": "<b>Самые нужные номера:</b>"},
    "pick": {
        "uz": "Boshqa raqamlar bo'limlarda. Pastdagi tugmalardan birini tanlang 👇",
        "ru": "Остальные номера по разделам. Выберите кнопку ниже 👇",
    },
    "copy_hint": {
        "uz": "<i>Raqamni bossangiz, nusxa olinadi.</i>",
        "ru": "<i>Нажмите на номер, чтобы скопировать.</i>",
    },
}


def _lang(lang: str) -> str:
    return "uz" if lang == "uz" else "ru"


def _numbers(phone_number: str) -> str:
    """Each number in monospace, so one tap copies it."""
    parts = split_phone_numbers(phone_number) or [phone_number]
    return " · ".join(f"<code>{html.escape(part, quote=False)}</code>" for part in parts)


def format_quick_numbers(lang: str) -> str:
    """The short list of the most needed numbers shown with the categories."""
    lines = [_TEXTS["quick"][_lang(lang)]]
    for number, label_uz, label_ru in QUICK_NUMBERS:
        label = label_uz if lang == "uz" else label_ru
        lines.append(f"<code>{number}</code> — {html.escape(label, quote=False)}")
    return "\n".join(lines)


def format_helplines(category_title: str, helplines: list[Helpline], lang: str) -> str:
    """One entry per organization: name with its numbers on one line, a short note below."""
    lines = [f"📂 <b>{html.escape(category_title, quote=False)}</b>", ""]
    for h in helplines:
        org_name = h.organization_uz if lang == "uz" else h.organization_ru
        desc = h.description_uz if lang == "uz" else h.description_ru
        lines.append(f"📞 {_numbers(h.phone_number)} — <b>{html.escape(org_name, quote=False)}</b>")
        if desc:
            lines.append(f"<i>{html.escape(desc, quote=False)}</i>")
        lines.append("")
    lines.append(_TEXTS["copy_hint"][_lang(lang)])
    return "\n".join(lines)


@router.message(F.text.in_(["📞 Ishonch telefon raqamlari", "📞 Телефоны доверия"]))
async def handle_helplines_menu(
    message: Message,
    session: AsyncSession,
    user: User | None = None,
) -> None:
    """Show public helpline categories as Reply Keyboard buttons."""
    lang = user.language if user else "uz"

    # Ensure defaults seeded if table was empty
    await HelplineService.seed_default_helplines(session)

    categories = await HelplineService.get_active_categories(session)

    if not categories:
        text = (
            "Hozircha ishonch telefonlari kiritilmagan."
            if lang == "uz"
            else "Телефоны доверия пока не добавлены."
        )
        await message.answer(text, reply_markup=main_menu_kb(lang))
        return

    text = "\n\n".join(
        [_TEXTS["title"][_lang(lang)], format_quick_numbers(lang), _TEXTS["pick"][_lang(lang)]]
    )

    kb = helplines_categories_reply_kb(categories, lang)
    await message.answer(text, reply_markup=kb)


@router.message(F.text.in_(["🔙 Asosiy menyuga qaytish", "🔙 Главное меню"]))
async def handle_helpline_back_to_main(
    message: Message,
    user: User | None = None,
) -> None:
    """Return from helplines catalog to the main reply menu."""
    lang = user.language if user else "uz"
    text = (
        "Asosiy menyu:"
        if lang == "uz"
        else "Главное меню:"
    )
    await message.answer(text, reply_markup=main_menu_kb(lang))


@router.message(F.text.startswith("📂 "))
async def handle_helpline_category_click(
    message: Message,
    session: AsyncSession,
    user: User | None = None,
) -> None:
    """Display helplines for the selected category upon reply button click."""
    if not message.text:
        return

    raw_category = message.text[2:].strip()  # strip "📂 "
    lang = user.language if user else "uz"

    helplines = await HelplineService.get_by_category(session, raw_category)

    # If not found directly, try fetching by checking matching category names
    if not helplines:
        stmt = (
            select(Helpline)
            .where(
                Helpline.is_active.is_(True),
                (Helpline.category_uz.ilike(f"%{raw_category}%"))
                | (Helpline.category_ru.ilike(f"%{raw_category}%")),
            )
            .order_by(Helpline.order.asc(), Helpline.id.asc())
        )
        res = await session.execute(stmt)
        helplines = list(res.scalars().all())

    categories = await HelplineService.get_active_categories(session)
    reply_kb = helplines_categories_reply_kb(categories, lang)

    if not helplines:
        err_msg = (
            "Ushbu bo'limda hozircha telefon raqamlari mavjud emas."
            if lang == "uz"
            else "В данном разделе пока нет номеров."
        )
        await message.answer(err_msg, reply_markup=reply_kb)
        return

    cat_title = helplines[0].category_uz if lang == "uz" else helplines[0].category_ru

    text = format_helplines(cat_title, helplines, lang)

    await message.answer(text, reply_markup=reply_kb)

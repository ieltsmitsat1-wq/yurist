"""«📄 Ariza namunalari»: free DOCX templates by category, with a paid "lawyer drafts it" upsell.

Callback data: ``tpl:home``, ``tpl:c:<category index>``, ``tpl:t:<template id>``.
The upsell button reuses the existing ``order_service:claim`` payment flow.
"""

import html
from contextlib import suppress

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.menu_sections import MENU_TEMPLATES
from app.db.models.doc_template import DocTemplate
from app.db.models.user import User
from app.services.doc_template_service import DocTemplateService
from app.services.docx_builder import build_docx, safe_filename

router = Router(name="templates_router")
router.message.filter(F.chat.type == "private")

TEXTS: dict[str, dict[str, str]] = {
    "home": {
        "uz": "📄 <b>Ariza namunalari</b>\n\nBepul namunani yuklab oling. Sohani tanlang:",
        "ru": "📄 <b>Образцы заявлений</b>\n\nСкачайте бесплатный образец. Выберите раздел:",
    },
    "pick": {"uz": "Namunani tanlang:", "ru": "Выберите образец:"},
    "empty": {
        "uz": "Namunalar hozircha qo'shilmagan.",
        "ru": "Образцы пока не добавлены.",
    },
    "stale": {"uz": "Ro'yxat yangilandi, qaytadan tanlang.", "ru": "Список обновился, выберите заново."},
    "caption": {
        "uz": "📄 <b>{title}</b> — bepul namuna.\n\nQavs ichidagi joylarni o'zingizning ma'lumotlaringiz bilan to'ldiring.",
        "ru": "📄 <b>{title}</b> — бесплатный образец.\n\nЗаполните места в скобках своими данными.",
    },
    "upsell": {"uz": "✍️ Yurist tayyorlab bersin", "ru": "✍️ Пусть составит юрист"},
    "back": {"uz": "🔙 Orqaga", "ru": "🔙 Назад"},
}


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def home_view(templates: list[DocTemplate], lang: str) -> tuple[str, InlineKeyboardMarkup]:
    by_key = {t.category_uz: t for t in reversed(templates)}  # first template of each category
    rows = [
        [_btn(by_key[key].localized(lang)[0], f"tpl:c:{i}")]
        for i, key in enumerate(DocTemplateService.categories(templates))
    ]
    return TEXTS["home"][lang], InlineKeyboardMarkup(inline_keyboard=rows)


def category_view(
    templates: list[DocTemplate], ci: int, lang: str
) -> tuple[str, InlineKeyboardMarkup] | None:
    keys = DocTemplateService.categories(templates)
    if not 0 <= ci < len(keys):
        return None
    items = [t for t in templates if t.category_uz == keys[ci]]
    rows = [[_btn(t.localized(lang)[1], f"tpl:t:{t.id}")] for t in items]
    rows.append([_btn(TEXTS["back"][lang], "tpl:home")])
    title = f"📂 <b>{html.escape(items[0].localized(lang)[0])}</b>\n\n{TEXTS['pick'][lang]}"
    return title, InlineKeyboardMarkup(inline_keyboard=rows)


def template_kb(templates: list[DocTemplate], template: DocTemplate, lang: str) -> InlineKeyboardMarkup:
    ci = DocTemplateService.categories(templates).index(template.category_uz)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn(TEXTS["upsell"][lang], "order_service:claim")],
            [_btn(TEXTS["back"][lang], f"tpl:c:{ci}")],
        ]
    )


@router.message(Command("namunalar"))
@router.message(F.text.in_(set(MENU_TEMPLATES.values())))
async def handle_templates_menu(message: Message, session: AsyncSession, user: User | None = None) -> None:
    lang = _lang(user)
    templates = await DocTemplateService.list_active(session)
    if not templates:
        await message.answer(TEXTS["empty"][lang])
        return
    text, kb = home_view(templates, lang)
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("tpl:"))
async def cb_templates(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    message = callback.message
    lang = _lang(user)
    if not isinstance(message, Message):
        await callback.answer()
        return
    templates = await DocTemplateService.list_active(session)
    parts = (callback.data or "").split(":")
    arg = int(parts[2]) if len(parts) == 3 and parts[2].isdigit() else None

    if parts[1] == "t" and arg is not None:
        template = next((t for t in templates if t.id == arg), None)
        if template is not None:
            await callback.answer()
            _, title, body = template.localized(lang)
            original = await DocTemplateService.file_data(session, template.id) if template.file_name else None
            document = (
                BufferedInputFile(original, filename=template.file_name or safe_filename(title))
                if original
                else BufferedInputFile(build_docx(title, body), filename=safe_filename(title))
            )
            await message.answer_document(
                document,
                caption=TEXTS["caption"][lang].format(title=html.escape(title)),
                reply_markup=template_kb(templates, template, lang),
            )
            return

    view: tuple[str, InlineKeyboardMarkup] | None = None
    if templates and parts[1] == "home":
        view = home_view(templates, lang)
    elif templates and parts[1] == "c" and arg is not None:
        view = category_view(templates, arg, lang)

    if view is None:
        await callback.answer(TEXTS["stale"][lang] if templates else TEXTS["empty"][lang], show_alert=True)
        if not templates:
            return
        view = home_view(templates, lang)
    else:
        await callback.answer()
    if message.document:  # "back" under a sent file: start a fresh list instead of editing the file
        await message.answer(view[0], reply_markup=view[1])
        return
    with suppress(TelegramBadRequest):  # "message is not modified" on a double tap
        await message.edit_text(view[0], reply_markup=view[1])

"""«⚖️ Sudlar» section: court type → region → court card, data from the courts Google Sheet.

Callback data uses list indexes to stay under Telegram's 64-byte limit:
``crt:home``, ``crt:t:<type>``, ``crt:r:<type>:<region>``, ``crt:c:<court>``;
staff phones (separate sheet): ``crt:s``, ``crt:sr:<region>``, ``crt:sp:<page>``.
"""

import html
from contextlib import suppress

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.bot.keyboards.keyboards import MENU_COURTS
from app.db.models.user import User
from app.services import courts_sheet as cs

router = Router(name="courts_router")
router.message.filter(F.chat.type == "private")

TEXTS: dict[str, dict[str, str]] = {
    "types": {"uz": "⚖️ <b>Sudlar</b>\n\nSud turini tanlang:", "ru": "⚖️ <b>Суды</b>\n\nВыберите вид суда:"},
    "regions": {"uz": "Viloyatni tanlang:", "ru": "Выберите регион:"},
    "courts": {"uz": "Sudni tanlang:", "ru": "Выберите суд:"},
    "empty": {
        "uz": "Sudlar ro'yxati hozircha yuklanmadi. Birozdan keyin qayta urinib ko'ring.",
        "ru": "Список судов пока не загружен. Попробуйте чуть позже.",
    },
    "stale": {"uz": "Ro'yxat yangilandi, qaytadan tanlang.", "ru": "Список обновился, выберите заново."},
    "back": {"uz": "🔙 Orqaga", "ru": "🔙 Назад"},
    "address": {"uz": "Manzil", "ru": "Адрес"},
    "phone": {"uz": "Tel.", "ru": "Тел."},
    "schedule": {"uz": "📅 Sud majlislari jadvali", "ru": "📅 График заседаний"},
    "map": {"uz": "📍 Xaritada ko'rish", "ru": "📍 На карте"},
    "staff": {"uz": "👥 Sud xodimlari telefonlari", "ru": "👥 Телефоны сотрудников судов"},
}


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


def _kb(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def types_view(courts: list[cs.Court], lang: str, has_staff: bool = False) -> tuple[str, InlineKeyboardMarkup]:
    rows = [[_btn(turi, f"crt:t:{i}")] for i, turi in enumerate(cs.court_types(courts))]
    if has_staff:
        rows.append([_btn(TEXTS["staff"][lang], "crt:s")])
    return TEXTS["types"][lang], _kb(rows)


def staff_regions_view(pages: list[cs.StaffPage], lang: str) -> tuple[str, InlineKeyboardMarkup] | None:
    regions = cs.staff_regions(pages)
    if not regions:
        return None
    buttons = [_btn(r, f"crt:sr:{ri}") for ri, r in enumerate(regions)]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    title = f"<b>{TEXTS['staff'][lang]}</b>\n\n{TEXTS['regions'][lang]}"
    return title, _kb([*rows, [_btn(TEXTS["back"][lang], "crt:home")]])


def staff_region_view(pages: list[cs.StaffPage], ri: int, lang: str) -> tuple[str, InlineKeyboardMarkup] | None:
    regions = cs.staff_regions(pages)
    if not 0 <= ri < len(regions):
        return None
    rows = [[_btn(p.nomi, f"crt:sp:{i}")] for i, p in cs.staff_in(pages, regions[ri])]
    title = f"👥 <b>{html.escape(regions[ri])}</b>\n\n{TEXTS['courts'][lang]}"
    return title, _kb([*rows, [_btn(TEXTS["back"][lang], "crt:s")]])


def staff_page_view(pages: list[cs.StaffPage], index: int, lang: str) -> tuple[str, InlineKeyboardMarkup] | None:
    if not 0 <= index < len(pages):
        return None
    page = pages[index]
    ri = cs.staff_regions(pages).index(page.viloyat)
    text = html.escape(page.matn[:3800])  # Telegram's message limit is 4096 after escaping
    return text, _kb([[_btn(TEXTS["back"][lang], f"crt:sr:{ri}")]])


def type_view(courts: list[cs.Court], ti: int, lang: str) -> tuple[str, InlineKeyboardMarkup] | None:
    types = cs.court_types(courts)
    if not 0 <= ti < len(types):
        return None
    turi = types[ti]
    regions = cs.regions(courts, turi)
    back = [_btn(TEXTS["back"][lang], "crt:home")]
    if not regions:  # e.g. the Supreme Court: no regional split
        rows = [[_btn(c.nomi, f"crt:c:{i}")] for i, c in cs.courts_in(courts, turi, "")]
        return f"<b>{html.escape(turi)}</b>\n\n{TEXTS['courts'][lang]}", _kb([*rows, back])
    buttons = [_btn(r, f"crt:r:{ti}:{ri}") for ri, r in enumerate(regions)]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    return f"<b>{html.escape(turi)}</b>\n\n{TEXTS['regions'][lang]}", _kb([*rows, back])


def region_view(courts: list[cs.Court], ti: int, ri: int, lang: str) -> tuple[str, InlineKeyboardMarkup] | None:
    types = cs.court_types(courts)
    if not 0 <= ti < len(types):
        return None
    regions = cs.regions(courts, types[ti])
    if not 0 <= ri < len(regions):
        return None
    rows = [[_btn(c.nomi, f"crt:c:{i}")] for i, c in cs.courts_in(courts, types[ti], regions[ri])]
    title = f"📍 <b>{html.escape(regions[ri])}</b>\n{html.escape(types[ti])}\n\n{TEXTS['courts'][lang]}"
    return title, _kb([*rows, [_btn(TEXTS["back"][lang], f"crt:t:{ti}")]])


def court_view(courts: list[cs.Court], index: int, lang: str) -> tuple[str, InlineKeyboardMarkup] | None:
    if not 0 <= index < len(courts):
        return None
    court = courts[index]
    lines = [f"🏛 <b>{html.escape(court.nomi)}</b>"]
    if court.manzil:
        lines.append(f"{TEXTS['address'][lang]}: {html.escape(court.manzil)}")
    if court.telefon:
        lines.append(f"{TEXTS['phone'][lang]}: {html.escape(court.telefon)}")
    if court.email:
        lines.append(f"E-mail: {html.escape(court.email)}")

    rows: list[list[InlineKeyboardButton]] = []
    if court.jadval_url.startswith("http"):
        rows.append([InlineKeyboardButton(text=TEXTS["schedule"][lang], url=court.jadval_url)])
    if court.lat is not None and court.lon is not None:
        map_url = f"https://maps.google.com/?q={court.lat},{court.lon}"
        rows.append([InlineKeyboardButton(text=TEXTS["map"][lang], url=map_url)])

    types = cs.court_types(courts)
    ti = types.index(court.turi)
    regions = cs.regions(courts, court.turi)
    back = f"crt:r:{ti}:{regions.index(court.viloyat)}" if court.viloyat in regions else f"crt:t:{ti}"
    rows.append([_btn(TEXTS["back"][lang], back)])
    return "\n".join(lines), _kb(rows)


@router.message(F.text.in_(set(MENU_COURTS.values())))
async def handle_courts_menu(message: Message, user: User | None = None) -> None:
    lang = _lang(user)
    courts = await cs.load_courts()
    if not courts:
        await message.answer(TEXTS["empty"][lang])
        return
    text, kb = types_view(courts, lang, has_staff=bool(await cs.load_staff()))
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("crt:"))
async def cb_courts(callback: CallbackQuery, user: User | None = None) -> None:
    message = callback.message
    lang = _lang(user)
    if not isinstance(message, Message):
        await callback.answer()
        return
    courts = await cs.load_courts()
    staff = await cs.load_staff()
    parts = (callback.data or "").split(":")
    view: tuple[str, InlineKeyboardMarkup] | None = None
    if courts and all(p.isdigit() for p in parts[2:]):
        nums = [int(p) for p in parts[2:]]
        if parts[1] == "home":
            view = types_view(courts, lang, has_staff=bool(staff))
        elif parts[1] == "s" and not nums:
            view = staff_regions_view(staff, lang)
        elif parts[1] == "sr" and len(nums) == 1:
            view = staff_region_view(staff, nums[0], lang)
        elif parts[1] == "sp" and len(nums) == 1:
            view = staff_page_view(staff, nums[0], lang)
        elif parts[1] == "t" and len(nums) == 1:
            view = type_view(courts, nums[0], lang)
        elif parts[1] == "r" and len(nums) == 2:
            view = region_view(courts, nums[0], nums[1], lang)
        elif parts[1] == "c" and len(nums) == 1:
            view = court_view(courts, nums[0], lang)
    if view is None:
        await callback.answer(TEXTS["stale"][lang] if courts else TEXTS["empty"][lang], show_alert=True)
        if courts:
            text, kb = types_view(courts, lang, has_staff=bool(staff))
            with suppress(TelegramBadRequest):
                await message.edit_text(text, reply_markup=kb)
        return
    await callback.answer()
    with suppress(TelegramBadRequest):  # "message is not modified" on a double tap
        await message.edit_text(view[0], reply_markup=view[1], disable_web_page_preview=True)

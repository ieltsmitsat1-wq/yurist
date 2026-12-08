"""Moliya section (F9): /moliya menu, quick entries (/m taksiga 20 ming), wallets, reports."""

import html
import logging
from datetime import timedelta

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.finance import WALLET_KINDS, WALLET_PERSONAL, FinanceEntry, FinanceWallet
from app.db.models.user import User
from app.services import finance_service as fs
from app.services.push_service import today_tashkent

logger = logging.getLogger(__name__)

router = Router(name="finance_router")
router.message.filter(F.chat.type == "private")

MONTHS = (
    "Yanvar", "Fevral", "Mart", "Aprel", "May", "Iyun",
    "Iyul", "Avgust", "Sentabr", "Oktabr", "Noyabr", "Dekabr",
)  # fmt: skip

ENTRY_HELP = (
    "✍️ Yozuvni oddiy so'z bilan yuboring, masalan:\n"
    "• <code>taksiga 20 ming</code>\n"
    "• <code>bozor 150000</code>\n"
    "• <code>kecha oylik 5 mln</code>\n"
    "• <code>Aliga qarz berdim 300 ming</code>\n"
    "• <code>qarzimni to'ladim 100k</code>\n\n"
    "Bir nechta yozuvni ketma-ket yuborishingiz mumkin. Chiqish: /menu"
)


class FinanceStates(StatesGroup):
    waiting_entry = State()
    waiting_wallet_name = State()
    waiting_join_code = State()


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("➕ Yozuv qo'shish", "fin:add")],
            [_btn("📊 Shu oy", "fin:month:0"), _btn("📅 O'tgan oy", "fin:month:1")],
            [_btn("🤝 Qarzlar", "fin:debts"), _btn("👛 Hamyonlar", "fin:wallets")],
        ]
    )


def entry_kb(entry_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn("🏷 Toifani o'zgartirish", f"fin:cat:{entry_id}"), _btn("↩️ Bekor qilish", f"fin:del:{entry_id}")]]
    )


def category_kb(entry_id: int) -> InlineKeyboardMarkup:
    items = [(key, label) for key, label in fs.CATEGORY_LABELS.items() if key != "qarz"]
    rows = [
        [_btn(label, f"fin:setcat:{entry_id}:{key}") for key, label in items[i : i + 2]]
        for i in range(0, len(items), 2)
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _wallet_title(wallet: FinanceWallet) -> str:
    return f"{fs.WALLET_KIND_LABELS[wallet.kind]} · {html.escape(wallet.name)}"


async def _send_menu(message: Message, session: AsyncSession, user: User) -> None:
    wallet = await fs.get_current_wallet(session, user)
    today = today_tashkent()
    start, end = fs.month_bounds(today)
    summary = await fs.summarize(session, wallet.id, start, end)
    text = (
        f"💰 <b>Moliya</b>\nHamyon: {_wallet_title(wallet)}\n\n"
        f"{MONTHS[today.month - 1]}: kirim {fs.money(summary.income)}, chiqim {fs.money(summary.expense)}\n\n"
        "Tez yozish: <code>/m taksiga 20 ming</code>"
    )
    await message.answer(text, reply_markup=menu_kb())


async def _save_entry(message: Message, session: AsyncSession, user: User, text: str) -> None:
    parsed = fs.parse_quick_entry(text)
    if parsed is None:
        await message.answer("Summani topa olmadim.\n\n" + ENTRY_HELP)
        return
    wallet = await fs.get_current_wallet(session, user)
    entry = await fs.add_entry(session, user, wallet, parsed)
    hint = "\n\n⚠️ Summa juda kichik: «ming» yozishni unutmadingizmi?" if entry.amount < 1000 else ""
    await message.answer(
        f"{fs.format_entry(entry)}\n👛 {_wallet_title(wallet)}{hint}", reply_markup=entry_kb(entry.id)
    )


# ---------------------------------------------------------------- commands


@router.message(Command("moliya"))
async def handle_finance_menu(message: Message, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        return
    await _send_menu(message, session, user)


@router.message(Command("m"))
async def handle_quick_entry_command(
    message: Message, command: CommandObject, session: AsyncSession, user: User | None = None
) -> None:
    if user is None:
        return
    if not command.args:
        await message.answer(ENTRY_HELP)
        return
    await _save_entry(message, session, user, command.args)


@router.message(Command("qoshilish"))
async def handle_join_command(
    message: Message, command: CommandObject, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    if user is None:
        return
    if not command.args:
        await state.set_state(FinanceStates.waiting_join_code)
        await message.answer("Hamyon taklif kodini yuboring (masalan: <code>A1B2C3D4</code>):")
        return
    await _join(message, session, user, command.args)


async def _join(message: Message, session: AsyncSession, user: User, code: str) -> None:
    wallet = await fs.join_wallet(session, user, code)
    if wallet is None:
        await message.answer("Bunday kodli oila yoki biznes hamyoni topilmadi.")
        return
    await message.answer(f"✅ Siz «{_wallet_title(wallet)}» hamyoniga qo'shildingiz. Yozuvlar endi shu hamyonga tushadi.")


# ---------------------------------------------------------------- states


@router.message(FinanceStates.waiting_entry, F.text)
async def handle_entry_text(message: Message, session: AsyncSession, user: User | None = None) -> None:
    if user is None or not message.text:
        return
    await _save_entry(message, session, user, message.text)


@router.message(FinanceStates.waiting_join_code, F.text)
async def handle_join_code(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    if user is None or not message.text:
        return
    await state.clear()
    await _join(message, session, user, message.text)


@router.message(FinanceStates.waiting_wallet_name, F.text)
async def handle_wallet_name(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    if user is None or not message.text:
        return
    data = await state.get_data()
    await state.clear()
    kind = data.get("wallet_kind", WALLET_PERSONAL)
    wallet = await fs.create_wallet(session, user, message.text, kind if kind in WALLET_KINDS else WALLET_PERSONAL)
    text = f"✅ Yangi hamyon: {_wallet_title(wallet)}. Yozuvlar endi shu hamyonga tushadi."
    if wallet.kind != WALLET_PERSONAL:
        text += (
            f"\n\nA'zolarni qo'shish uchun ularga shu buyruqni yuboring:\n<code>/qoshilish {wallet.invite_code}</code>"
        )
    await message.answer(text, reply_markup=menu_kb())


# ---------------------------------------------------------------- callbacks


async def _reply(callback: CallbackQuery, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
    if isinstance(callback.message, Message):
        await callback.message.answer(text, reply_markup=markup)
    await callback.answer()


@router.callback_query(F.data == "fin:add")
async def cb_add(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(FinanceStates.waiting_entry)
    await _reply(callback, ENTRY_HELP)


@router.callback_query(F.data.regexp(r"^fin:month:[01]$"))
async def cb_month(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    wallet = await fs.get_current_wallet(session, user)
    day = today_tashkent()
    if (callback.data or "").endswith(":1"):
        day = day.replace(day=1) - timedelta(days=1)
    start, end = fs.month_bounds(day)
    summary = await fs.summarize(session, wallet.id, start, end)
    await _reply(callback, fs.format_summary(f"{wallet.name}: {MONTHS[day.month - 1]} {day.year}", summary))


@router.callback_query(F.data == "fin:debts")
async def cb_debts(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    wallet = await fs.get_current_wallet(session, user)
    await _reply(callback, fs.format_debts(await fs.debt_summary(session, wallet.id)))


@router.callback_query(F.data == "fin:wallets")
async def cb_wallets(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    await fs.get_current_wallet(session, user)  # make sure a personal wallet exists
    wallets = await fs.list_wallets(session, user)
    lines = ["👛 <b>Hamyonlar</b>", ""]
    rows: list[list[InlineKeyboardButton]] = []
    for wallet, is_current in wallets:
        mark = "✅ " if is_current else ""
        lines.append(f"{mark}{_wallet_title(wallet)}")
        if wallet.kind != WALLET_PERSONAL and wallet.owner_user_id == user.id:
            lines.append(f"   Taklif: <code>/qoshilish {wallet.invite_code}</code>")
        if not is_current:
            rows.append([_btn(f"↪️ {wallet.name}", f"fin:use:{wallet.id}")])
        if wallet.owner_user_id == user.id:
            report = "yoqiq" if wallet.daily_report else "o'chiq"
            rows.append([_btn(f"🌙 {wallet.name}: kechki hisobot 21:00 — {report}", f"fin:report:{wallet.id}")])
    rows.append([_btn("➕ Yangi hamyon", "fin:new"), _btn("🔗 Kod bilan qo'shilish", "fin:join")])
    await _reply(callback, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.regexp(r"^fin:use:\d+$"))
async def cb_use(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    wallet = await fs.switch_wallet(session, user, int((callback.data or "").rsplit(":", 1)[1]))
    if wallet is None:
        await callback.answer("Hamyon topilmadi", show_alert=True)
        return
    await callback.answer(f"Endi yozuvlar «{wallet.name}» hamyoniga tushadi", show_alert=True)


@router.callback_query(F.data.regexp(r"^fin:report:\d+$"))
async def cb_report(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    enabled = await fs.toggle_daily_report(session, user, int((callback.data or "").rsplit(":", 1)[1]))
    if enabled is None:
        await callback.answer("Faqat hamyon egasi o'zgartira oladi", show_alert=True)
        return
    await callback.answer(
        "🌙 Kechki hisobot yoqildi: har kuni 21:00 da kun yakuni keladi" if enabled else "Kechki hisobot o'chirildi",
        show_alert=True,
    )


@router.callback_query(F.data == "fin:new")
async def cb_new_wallet(callback: CallbackQuery) -> None:
    rows = [[_btn(fs.WALLET_KIND_LABELS[kind], f"fin:kind:{kind}")] for kind in WALLET_KINDS]
    await _reply(
        callback,
        "Hamyon turini tanlang:\n• Shaxsiy — faqat sizniki\n• Oila — a'zolar o'z telefonidan yozadi\n"
        "• Biznes — savdo, xarid, ijara, nasiya daftari",
        InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(F.data.regexp(r"^fin:kind:(personal|family|business)$"))
async def cb_kind(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(FinanceStates.waiting_wallet_name)
    await state.update_data(wallet_kind=(callback.data or "").rsplit(":", 1)[1])
    await _reply(callback, "Hamyon nomini yozing (masalan: «Oila», «Do'kon»):")


@router.callback_query(F.data == "fin:join")
async def cb_join(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(FinanceStates.waiting_join_code)
    await _reply(callback, "Hamyon taklif kodini yuboring:")


@router.callback_query(F.data.regexp(r"^fin:del:\d+$"))
async def cb_delete(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    if not await fs.delete_entry(session, user, int((callback.data or "").rsplit(":", 1)[1])):
        await callback.answer("Yozuv topilmadi", show_alert=True)
        return
    if isinstance(callback.message, Message):
        await callback.message.edit_text("↩️ Yozuv bekor qilindi.")
    await callback.answer()


@router.callback_query(F.data.regexp(r"^fin:cat:\d+$"))
async def cb_category_menu(callback: CallbackQuery) -> None:
    entry_id = int((callback.data or "").rsplit(":", 1)[1])
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=category_kb(entry_id))
    await callback.answer()


@router.callback_query(F.data.regexp(r"^fin:setcat:\d+:[a-z_]+$"))
async def cb_set_category(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    _, _, raw_id, category = (callback.data or "").split(":")
    entry: FinanceEntry | None = await fs.set_entry_category(session, user, int(raw_id), category)
    if entry is None:
        await callback.answer("O'zgartirib bo'lmadi", show_alert=True)
        return
    if isinstance(callback.message, Message):
        await callback.message.edit_text(fs.format_entry(entry), reply_markup=entry_kb(entry.id))
    await callback.answer(fs.CATEGORY_LABELS[category])

"""Investor va hamkor (F7): rules consent, moderated cards, feed, "Menga qiziq" and mutual contact reveal.

Callback data:
- form: ``inv:new`` → ``inv:agree`` → ``inv:role:<role>`` → ``inv:sec:<i>`` / ``inv:secdone`` → ``inv:reg:<i>``
  → ``inv:amt:<code>`` → text (about, terms) → ``inv:submit``
- feed: ``inv:feed:<offset>`` · ``inv:like:<card>:<offset>`` · ``inv:view:<card>``
- own card: ``inv:my`` · ``inv:hide`` · ``inv:show`` · ``inv:matches``
- moderation: ``inv:mod:ok:<card>`` · ``inv:mod:no:<card>`` → ``inv:rej:<card>:<code>``
"""

import html
import logging
from typing import Any

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.public.lawyer_request import is_staff, staff_chat_ids
from app.bot.i18n import t
from app.bot.keyboards.keyboards import phone_request_kb
from app.db.models.investor import CARD_ACTIVE, CARD_PENDING, INV_ROLES, InvCard
from app.db.models.user import User
from app.services import investor_service as inv

logger = logging.getLogger(__name__)

router = Router(name="investor_router")
router.message.filter(F.chat.type == "private")

RULES = (
    "💼 <b>Investor va g'oya egasini tanishtirish</b>\n\n"
    "Shartlar:\n"
    "• Platforma faqat loyiha egasi va investorni tanishtiradi; pul platformadan o'tmaydi.\n"
    "• Platforma maslahat yoki baho bermaydi, ma'lumotlar to'g'riligini kafolatlamaydi.\n"
    "• <b>NDA:</b> olingan ma'lumot uchinchi shaxslarga berilmaydi.\n"
    "• Aksiya yoki ulush sotish takliflari qabul qilinmaydi.\n"
    "• Har bir karta moderatsiyadan o'tadi.\n"
    "• Kontakt faqat ikki tomon ham «Menga qiziq» bosgandagina ochiladi.\n"
    "• Kontakt ochilgach, shartnomani huquqshunos orqali tuzish tavsiya etiladi."
)
REJECT_REASONS: dict[str, str] = {
    "rules": "Qoidalarga zid",
    "incomplete": "Ma'lumot to'liq emas",
    "share": "Aksiya/ulush sotish taklifi",
    "spam": "Reklama yoki spam",
}
DRAFT_ERRORS: dict[str, str] = {
    "invalid": "Ma'lumotlar to'liq emas. Kartani qaytadan to'ldiring: /investor",
    "short": "«O'zi haqida» kamida 20 belgi bo'lsin.",
    "share_sale": "❌ Aksiya yoki ulush sotish takliflari qabul qilinmaydi. Matnni o'zgartiring.",
}


class InvestorStates(StatesGroup):
    sectors = State()
    region = State()
    amount = State()
    about = State()
    terms = State()
    confirm = State()


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _kb(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=list(rows))


def menu_kb() -> InlineKeyboardMarkup:
    return _kb(
        [_btn("🔎 Kartalarni ko'rish", "inv:feed:0")],
        [_btn("🪪 Mening kartam", "inv:my"), _btn("💡 Qiziqishlarim", "inv:matches")],
        [_btn("✍️ Karta yaratish / yangilash", "inv:new")],
    )


def _grid(items: tuple[str, ...] | list[str], prefix: str, per_row: int = 2, marked: set[int] | None = None) -> list[list[InlineKeyboardButton]]:
    marked = marked or set()
    buttons = [_btn(("✅ " if i in marked else "") + label, f"{prefix}:{i}") for i, label in enumerate(items)]
    return [buttons[i : i + per_row] for i in range(0, len(buttons), per_row)]


def moderation_kb(card_id: int) -> InlineKeyboardMarkup:
    return _kb([_btn("✅ Tasdiqlash", f"inv:mod:ok:{card_id}"), _btn("❌ Rad etish", f"inv:mod:no:{card_id}")])


async def _reply(callback: CallbackQuery, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
    if isinstance(callback.message, Message):
        await callback.message.answer(text, reply_markup=markup, disable_web_page_preview=True)
    await callback.answer()


async def _safe_send(bot: Bot, chat_id: int, text: str, markup: InlineKeyboardMarkup | None = None) -> bool:
    try:
        await bot.send_message(chat_id, text, reply_markup=markup, disable_web_page_preview=True)
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("Investor: could not send to %s: %s", chat_id, e)
        return False


def _tail(data: str | None) -> str:
    return (data or "").rsplit(":", 1)[-1]


# ---------------------------------------------------------------- menu


@router.message(Command("investor"))
async def handle_investor_menu(message: Message, state: FSMContext, session: AsyncSession, user: User | None = None) -> None:
    await state.clear()
    text = RULES
    if user is not None:
        card = await inv.get_my_card(session, user)
        if card is not None:
            text += f"\n\nSizning kartangiz: {inv.ROLE_LABELS[card.role]} · {inv.STATUS_LABELS[card.status]}"
    await message.answer(text, reply_markup=menu_kb())


@router.callback_query(F.data == "inv:home")
async def cb_home(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await _reply(callback, RULES, menu_kb())


# ---------------------------------------------------------------- card form


@router.callback_query(F.data == "inv:new")
async def cb_new(callback: CallbackQuery) -> None:
    await _reply(
        callback,
        f"{RULES}\n\nShartlarga rozimisiz?",
        _kb([_btn("✅ Roziman", "inv:agree"), _btn("❌ Rad etaman", "inv:home")]),
    )


@router.callback_query(F.data == "inv:agree")
async def cb_agree(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    if not user.phone_number:
        lang = user.language or "uz"
        if isinstance(callback.message, Message):
            await callback.message.answer(t("phone_required", lang), reply_markup=phone_request_kb(lang))
        await callback.answer()
        return
    await state.clear()
    rows = [[_btn(inv.ROLE_LABELS[role], f"inv:role:{role}")] for role in INV_ROLES]
    await _reply(callback, "1/6. Siz kimsiz?", _kb(*rows))


@router.callback_query(F.data.regexp(r"^inv:role:(investor|project|partner)$"))
async def cb_role(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(InvestorStates.sectors)
    await state.update_data(role=_tail(callback.data), sectors=[])
    await _reply(
        callback,
        f"2/6. Sohalarni tanlang (ko'pi bilan {inv.MAX_SECTORS} ta), so'ng «Tayyor»ni bosing:",
        _kb(*_grid(inv.SECTORS, "inv:sec"), [_btn("➡️ Tayyor", "inv:secdone")]),
    )


@router.callback_query(InvestorStates.sectors, F.data.regexp(r"^inv:sec:\d+$"))
async def cb_sector(callback: CallbackQuery, state: FSMContext) -> None:
    index = int(_tail(callback.data))
    if index >= len(inv.SECTORS):
        await callback.answer()
        return
    chosen: list[int] = list((await state.get_data()).get("sectors", []))
    if index in chosen:
        chosen.remove(index)
    elif len(chosen) >= inv.MAX_SECTORS:
        await callback.answer(f"Ko'pi bilan {inv.MAX_SECTORS} ta soha", show_alert=True)
        return
    else:
        chosen.append(index)
    await state.update_data(sectors=chosen)
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(
            reply_markup=_kb(*_grid(inv.SECTORS, "inv:sec", marked=set(chosen)), [_btn("➡️ Tayyor", "inv:secdone")])
        )
    await callback.answer()


@router.callback_query(InvestorStates.sectors, F.data == "inv:secdone")
async def cb_sectors_done(callback: CallbackQuery, state: FSMContext) -> None:
    if not (await state.get_data()).get("sectors"):
        await callback.answer("Kamida bitta soha tanlang", show_alert=True)
        return
    await state.set_state(InvestorStates.region)
    await _reply(callback, "3/6. Hududni tanlang:", _kb(*_grid(inv.REGIONS, "inv:reg")))


@router.callback_query(InvestorStates.region, F.data.regexp(r"^inv:reg:\d+$"))
async def cb_region(callback: CallbackQuery, state: FSMContext) -> None:
    index = int(_tail(callback.data))
    if index >= len(inv.REGIONS):
        await callback.answer()
        return
    await state.update_data(region=inv.REGIONS[index])
    await state.set_state(InvestorStates.amount)
    rows = [[_btn(label, f"inv:amt:{code}")] for code, label in inv.AMOUNT_LABELS.items()]
    data = await state.get_data()
    question = "Qancha mablag' kiritmoqchisiz?" if data.get("role") == "investor" else "Qancha mablag' kerak yoki hissangiz?"
    await _reply(callback, f"4/6. {question}", _kb(*rows))


@router.callback_query(InvestorStates.amount, F.data.regexp(r"^inv:amt:[a-z0-9_]+$"))
async def cb_amount(callback: CallbackQuery, state: FSMContext) -> None:
    code = _tail(callback.data)
    if code not in inv.AMOUNT_LABELS:
        await callback.answer()
        return
    await state.update_data(amount=code)
    await state.set_state(InvestorStates.about)
    await _reply(
        callback,
        "5/6. O'zingiz yoki loyihangiz haqida yozing (20–800 belgi): nima qilasiz, qanday tajriba, nimaga erishmoqchisiz.",
    )


@router.message(InvestorStates.about, F.text)
async def handle_about(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    if len(text) < 20:
        await message.answer(DRAFT_ERRORS["short"])
        return
    if inv.offers_share_sale(text):
        await message.answer(DRAFT_ERRORS["share_sale"])
        return
    await state.update_data(about=text[: inv.ABOUT_MAX])
    await state.set_state(InvestorStates.terms)
    await message.answer("6/6. Hamkorlik shartlaringiz (masalan: foyda ulushi, muddat). Bo'lmasa «-» yuboring.")


@router.message(InvestorStates.terms, F.text)
async def handle_terms(message: Message, state: FSMContext, user: User | None = None) -> None:
    raw = (message.text or "").strip()
    terms = None if raw in {"-", "—"} else raw[: inv.TERMS_MAX]
    if terms and inv.offers_share_sale(terms):
        await message.answer(DRAFT_ERRORS["share_sale"])
        return
    await state.update_data(terms=terms)
    await state.set_state(InvestorStates.confirm)
    draft = _draft(await state.get_data())
    preview = InvCard(
        id=0, owner_user_id=0, role=draft.role, sectors="; ".join(draft.sectors), region=draft.region,
        amount_range=draft.amount_range, about=draft.about, terms=draft.terms, status=CARD_PENDING,
    )  # fmt: skip
    await message.answer(
        f"Karta ko'rinishi:\n\n{inv.format_card(preview, user)}",
        reply_markup=_kb([_btn("📤 Moderatsiyaga yuborish", "inv:submit")], [_btn("✏️ Qaytadan", "inv:agree")]),
    )


def _draft(data: dict[str, Any]) -> inv.CardDraft:
    raw_sectors = data.get("sectors")
    sector_ids = [i for i in raw_sectors if isinstance(i, int) and 0 <= i < len(inv.SECTORS)] if isinstance(raw_sectors, list) else []
    terms = data.get("terms")
    return inv.CardDraft(
        role=str(data.get("role", "")),
        sectors=[inv.SECTORS[i] for i in sector_ids],
        region=str(data.get("region", "")),
        amount_range=str(data.get("amount", "")),
        about=str(data.get("about", "")),
        terms=terms if isinstance(terms, str) else None,
    )


@router.callback_query(InvestorStates.confirm, F.data == "inv:submit")
async def cb_submit(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    if user is None:
        await callback.answer()
        return
    result = await inv.save_card(session, user, _draft(await state.get_data()))
    await state.clear()
    if isinstance(result, str):
        await _reply(callback, DRAFT_ERRORS[result])
        return
    await send_to_moderation(bot, session, result, user)
    await _reply(callback, f"✅ Karta №{result.id} moderatsiyaga yuborildi. Tasdiqlangach, xabar beraman.", menu_kb())


async def send_to_moderation(bot: Bot, session: AsyncSession, card: InvCard, owner: User) -> int:
    text = f"🛂 <b>Investor: karta №{card.id} moderatsiyaga</b>\nMuallif: {inv.contact_line(owner)}\n\n{inv.format_card(card)}"
    delivered = 0
    for chat_id in await staff_chat_ids(session):
        delivered += await _safe_send(bot, chat_id, text, moderation_kb(card.id))
    return delivered


# ---------------------------------------------------------------- moderation


@router.callback_query(F.data.regexp(r"^inv:mod:(ok|no):\d+$"))
async def cb_moderate(callback: CallbackQuery, session: AsyncSession, bot: Bot) -> None:
    if not callback.from_user or not await is_staff(session, callback.from_user.id):
        await callback.answer("Faqat moderator uchun.", show_alert=True)
        return
    _, _, action, raw_id = (callback.data or "").split(":")
    card = await session.get(InvCard, int(raw_id))
    if card is None or card.status != CARD_PENDING:
        await callback.answer("Karta allaqachon ko'rib chiqilgan.", show_alert=True)
        return
    if action == "no":
        rows = [[_btn(label, f"inv:rej:{card.id}:{code}")] for code, label in REJECT_REASONS.items()]
        if isinstance(callback.message, Message):
            await callback.message.edit_reply_markup(reply_markup=_kb(*rows))
        await callback.answer("Sababni tanlang")
        return
    await inv.moderate(session, card, True, callback.from_user.full_name)
    await _finish_moderation(callback, bot, session, card, "✅ Tasdiqlandi")


@router.callback_query(F.data.regexp(r"^inv:rej:\d+:[a-z]+$"))
async def cb_reject(callback: CallbackQuery, session: AsyncSession, bot: Bot) -> None:
    if not callback.from_user or not await is_staff(session, callback.from_user.id):
        await callback.answer("Faqat moderator uchun.", show_alert=True)
        return
    _, _, raw_id, code = (callback.data or "").split(":")
    card = await session.get(InvCard, int(raw_id))
    if card is None or card.status != CARD_PENDING or code not in REJECT_REASONS:
        await callback.answer("Karta allaqachon ko'rib chiqilgan.", show_alert=True)
        return
    await inv.moderate(session, card, False, callback.from_user.full_name, REJECT_REASONS[code])
    await _finish_moderation(callback, bot, session, card, f"❌ Rad etildi: {REJECT_REASONS[code]}")


async def _finish_moderation(callback: CallbackQuery, bot: Bot, session: AsyncSession, card: InvCard, label: str) -> None:
    name = html.escape(callback.from_user.full_name if callback.from_user else "")
    if isinstance(callback.message, Message) and callback.message.text is not None:
        try:
            await callback.message.edit_text(f"{callback.message.html_text}\n\n<b>Holat:</b> {label} — {name}")
        except Exception as e:  # noqa: BLE001
            logger.debug("Could not update moderation card: %s", e)
    await callback.answer(label)
    owner = await session.get(User, card.owner_user_id)
    if owner is None or owner.platform != "telegram":
        return
    if card.status == CARD_ACTIVE:
        text = f"✅ Kartangiz №{card.id} tasdiqlandi va boshqalarga ko'rinadi. Kartalarni ko'rish: /investor"
    else:
        text = f"❌ Kartangiz №{card.id} rad etildi.\nSabab: {html.escape(card.reject_reason or '')}\nTuzatib qayta yuborish: /investor"
    await _safe_send(bot, owner.telegram_id, text)


# ---------------------------------------------------------------- feed and interests


@router.callback_query(F.data.regexp(r"^inv:feed:\d+$"))
async def cb_feed(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    offset = int(_tail(callback.data))
    card, total = await inv.feed(session, user, offset)
    if card is None:
        await _reply(callback, "Hozircha mos kartalar yo'q. Keyinroq qayta ko'ring.", menu_kb())
        return
    owner = await session.get(User, card.owner_user_id)
    text = f"{(offset % total) + 1}/{total}\n\n{inv.format_card(card, owner, await inv.open_contacts_count(session, card))}"
    await _reply(
        callback,
        text,
        _kb(
            [_btn("💡 Menga qiziq", f"inv:like:{card.id}:{offset}"), _btn("➡️ Keyingi", f"inv:feed:{offset + 1}")],
            [_btn("🏠 Menyu", "inv:home")],
        ),
    )


@router.callback_query(F.data.regexp(r"^inv:view:\d+$"))
async def cb_view(callback: CallbackQuery, session: AsyncSession) -> None:
    card = await session.get(InvCard, int(_tail(callback.data)))
    if card is None or card.status != CARD_ACTIVE:
        await callback.answer("Karta faol emas", show_alert=True)
        return
    owner = await session.get(User, card.owner_user_id)
    await _reply(
        callback,
        inv.format_card(card, owner, await inv.open_contacts_count(session, card)),
        _kb([_btn("💡 Menga ham qiziq", f"inv:like:{card.id}:0")]),
    )


@router.callback_query(F.data.regexp(r"^inv:like:\d+:\d+$"))
async def cb_like(callback: CallbackQuery, session: AsyncSession, bot: Bot, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    _, _, raw_card, _offset = (callback.data or "").split(":")
    result = await inv.add_interest(session, user, int(raw_card))
    messages = {
        "inactive": "Bu karta endi faol emas.",
        "self": "Bu sizning kartangiz.",
        "no_card": "Avval o'z kartangizni yarating va moderatsiyadan o'tkazing: «✍️ Karta yaratish».",
        "duplicate": "Siz bu kartaga allaqachon qiziqish bildirgansiz.",
    }
    if result.status in messages:
        await callback.answer(messages[result.status], show_alert=True)
        return
    card = result.card
    assert card is not None
    owner = await session.get(User, card.owner_user_id)
    if owner is None:
        await callback.answer()
        return
    my_card = await inv.get_my_card(session, user)
    if result.status == "new":
        await callback.answer("💡 Qiziqishingiz yuborildi. Ular ham qiziqsa, kontaktlar ochiladi.", show_alert=True)
        if my_card is not None:
            await _safe_send(
                bot,
                owner.telegram_id,
                f"💡 Kartangizga qiziqish bildirishdi:\n\n{inv.format_card(my_card, user)}",
                _kb([_btn("💡 Menga ham qiziq", f"inv:like:{my_card.id}:0")]),
            )
        return
    # Mutual: open contacts to both sides.
    await callback.answer("🎉 O'zaro qiziqish! Kontaktlar ochildi.", show_alert=True)
    advice = "\n\n⚖️ Kelishuvni huquqshunos orqali yozma shartnoma bilan rasmiylashtiring (NDA shartlari amal qiladi)."
    await _safe_send(bot, user.telegram_id, f"🎉 O'zaro qiziqish: karta №{card.id}\nKontakt: {inv.contact_line(owner)}{advice}")
    await _safe_send(
        bot, owner.telegram_id, f"🎉 O'zaro qiziqish: karta №{my_card.id if my_card else ''}\nKontakt: {inv.contact_line(user)}{advice}"
    )


@router.callback_query(F.data == "inv:matches")
async def cb_matches(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    matches = await inv.mutual_matches(session, user)
    incoming = await inv.incoming_interest_count(session, user)
    lines = ["💡 <b>Qiziqishlarim</b>", "", f"Kartangizga qiziqqanlar: {incoming}", f"O'zaro (kontakt ochiq): {len(matches)}"]
    for card, owner in matches:
        lines.append(f"\n{inv.ROLE_LABELS[card.role]} №{card.id} · {html.escape(card.sectors)}\n{inv.contact_line(owner)}")
    await _reply(callback, "\n".join(lines), menu_kb())


@router.callback_query(F.data == "inv:my")
async def cb_my(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    card = await inv.get_my_card(session, user)
    if card is None:
        await _reply(callback, "Sizda hali karta yo'q.", _kb([_btn("✍️ Karta yaratish", "inv:new")]))
        return
    rows = [[_btn("✍️ Yangilash", "inv:new")]]
    if card.status == CARD_ACTIVE:
        rows.append([_btn("🙈 Yashirish", "inv:hide")])
    elif card.status == "hidden":
        rows.append([_btn("👁 Qayta ko'rsatish", "inv:show")])
    contacts = await inv.open_contacts_count(session, card)
    await _reply(callback, inv.format_card(card, user, contacts, with_status=True), _kb(*rows))


@router.callback_query(F.data.in_({"inv:hide", "inv:show"}))
async def cb_hide(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    card = await inv.set_hidden(session, user, hidden=callback.data == "inv:hide")
    if card is None:
        await callback.answer("Holatni o'zgartirib bo'lmadi", show_alert=True)
        return
    await callback.answer(inv.STATUS_LABELS[card.status], show_alert=True)

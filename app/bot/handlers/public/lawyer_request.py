"""TZ F5: client request to the lawyer, and the lawyer's Accept/Reject/Called buttons."""

import html
import logging
from collections.abc import Sequence

from aiogram import Bot, F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    WebAppInfo,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.public.drafting import transcribe_voice
from app.bot.i18n import t
from app.bot.keyboards.keyboards import MENU_LAWYER, payment_methods_kb, phone_request_kb
from app.bot.states import LawyerRequestStates
from app.core.config import settings
from app.db.models.lawyer_request import (
    STATUS_ACCEPTED,
    STATUS_CALLED,
    STATUS_CLOSED,
    STATUS_REJECTED,
    LawyerRequest,
)
from app.db.models.service import Service
from app.db.models.user import User
from app.services.access_service import AccessService
from app.services.chat_service import ChatService
from app.services.consultation_offer import pick_request_service
from app.services.lawyer_request_service import (
    Attachment,
    LawyerRequestService,
    decode_attachments,
    encode_attachments,
    is_off_hours,
)
from app.services.org_settings_service import OrgSettingsService
from app.services.payment_service import PaymentService
from app.services.services_sheet import sync_catalog
from app.services.user_profile import match_region, remember_region

logger = logging.getLogger(__name__)

router = Router(name="lawyer_request_router")

MAX_SUMMARY = 3000
MAX_ATTACHMENTS = 10
WEBAPP_PATH = "/webapp/lawyer-request"

Upload = tuple[str, bytes]  # (file name, content) of a file sent from the Mini App form

REGIONS: dict[str, list[str]] = {
    "uz": [
        "Toshkent shahri", "Toshkent viloyati", "Andijon", "Buxoro", "Farg'ona", "Jizzax",
        "Xorazm", "Namangan", "Navoiy", "Qashqadaryo", "Qoraqalpog'iston", "Samarqand",
        "Sirdaryo", "Surxondaryo", "Boshqa davlat",
    ],
    "ru": [
        "г. Ташкент", "Ташкентская обл.", "Андижан", "Бухара", "Фергана", "Джизак",
        "Хорезм", "Наманган", "Навои", "Кашкадарья", "Каракалпакстан", "Самарканд",
        "Сырдарья", "Сурхандарья", "Другая страна",
    ],
}

# Office visits are offered only where the firm has an office; everyone else gets a phone consultation.
OFFICE_REGIONS = {"Toshkent shahri", "Toshkent viloyati", "Namangan"}

VISIT_LABELS: dict[str, dict[str, str]] = {
    "phone": {"uz": "📞 Telefon orqali", "ru": "📞 По телефону"},
    "office": {"uz": "🏢 Ofisga tashrif", "ru": "🏢 Визит в офис"},
}

CONTACT_TIMES: dict[str, list[str]] = {
    "uz": ["📞 Hozir qo'ng'iroq", "🕘 Bugun ish vaqtida", "📅 Ertaga", "💬 Faqat Telegram'da yozish"],
    "ru": ["📞 Позвонить сейчас", "🕘 Сегодня в рабочее время", "📅 Завтра", "💬 Только в Telegram"],
}

TEXTS: dict[str, dict[str, str]] = {
    "webapp_intro": {
        "uz": "👤 <b>Huquqshunosga murojaat</b>\n\n"
        "Formani oching: hudud, ish mazmuni, hujjatlar va aloqa vaqtini bir joyda to'ldirasiz. "
        "Forma ochilmasa, «Chatda yozish»ni bosing.",
        "ru": "👤 <b>Обращение к юристу</b>\n\n"
        "Откройте форму: регион, суть дела, документы и время связи — в одном месте. "
        "Если форма не открывается, нажмите «Написать в чате».",
    },
    "open_form": {"uz": "📝 Formani ochish", "ru": "📝 Открыть форму"},
    "chat_instead": {"uz": "💬 Chatda yozish", "ru": "💬 Написать в чате"},
    "ask_region": {
        "uz": "👤 <b>Huquqshunosga murojaat</b>\n\n1/3. Qaysi hududdasiz?",
        "ru": "👤 <b>Обращение к юристу</b>\n\n1/3. В каком вы регионе?",
    },
    "change_region": {"uz": "✏️ Boshqa hudud", "ru": "✏️ Другой регион"},
    "ask_format": {
        "uz": "Maslahatni qanday olishni xohlaysiz?",
        "ru": "Как вам удобнее получить консультацию?",
    },
    "ask_summary": {
        "uz": "2/3. Ishingizni qisqacha yozing yoki ovozli xabar yuboring. "
        "Hujjat yoki rasm bo'lsa, ularni ham yuboring.",
        "ru": "2/3. Кратко опишите ситуацию текстом или голосом. "
        "Если есть документы или фото — отправьте их тоже.",
    },
    "got_part": {
        "uz": "✅ Qabul qilindi. Yana qo'shishingiz mumkin yoki «Davom etish»ni bosing.",
        "ru": "✅ Принято. Можете добавить ещё или нажмите «Продолжить».",
    },
    "next": {"uz": "➡️ Davom etish", "ru": "➡️ Продолжить"},
    "need_summary": {
        "uz": "Avval ishingizni qisqacha yozing (matn yoki ovoz).",
        "ru": "Сначала кратко опишите ситуацию (текст или голос).",
    },
    "too_many_files": {
        "uz": "Fayllar soni chegarasiga yetdingiz. «Davom etish»ni bosing.",
        "ru": "Достигнут лимит файлов. Нажмите «Продолжить».",
    },
    "ask_contact_time": {
        "uz": "3/3. Siz bilan qachon va qanday bog'lanish qulay?",
        "ru": "3/3. Когда и как с вами удобнее связаться?",
    },
    "sent": {
        "uz": "✅ Murojaatingiz №{id} huquqshunosga yuborildi. Huquqshunos siz bilan bog'lanadi.",
        "ru": "✅ Ваше обращение №{id} отправлено юристу. Юрист свяжется с вами.",
    },
    "pay": {
        "uz": "\n\n💵 Murojaat narxi: <b>{price}</b>. Huquqshunos to'lov tasdiqlangach ish boshlaydi — "
        "quyidagi tugma orqali to'lang.",
        "ru": "\n\n💵 Стоимость обращения: <b>{price}</b>. Юрист начнёт работу после подтверждения "
        "оплаты — оплатите кнопкой ниже.",
    },
    "off_hours": {
        "uz": "\n\n🕘 Hozir ish vaqtidan tashqari ({hours}). Huquqshunos ish vaqti boshlanganda bog'lanadi.",
        "ru": "\n\n🕘 Сейчас нерабочее время ({hours}). Юрист свяжется в начале рабочего дня.",
    },
    "status_accepted": {
        "uz": "✅ Murojaatingiz №{id} qabul qilindi. Huquqshunos siz bilan bog'lanadi.",
        "ru": "✅ Ваше обращение №{id} принято. Юрист свяжется с вами.",
    },
    "status_rejected": {
        "uz": "Murojaatingiz №{id} bo'yicha huquqshunos hozir yordam bera olmaydi. "
        "Savolingizni «💬 Yuridik savol berish» bo'limida yozishingiz mumkin.",
        "ru": "По обращению №{id} юрист сейчас не сможет помочь. "
        "Вы можете задать вопрос в разделе «💬 Задать правовой вопрос».",
    },
    "status_closed": {
        "uz": "Murojaatingiz №{id} yopildi. Rahmat!",
        "ru": "Обращение №{id} закрыто. Спасибо!",
    },
    "failed": {
        "uz": "Murojaatni yuborishda xatolik yuz berdi. Birozdan so'ng qayta urinib ko'ring.",
        "ru": "Не удалось отправить обращение. Попробуйте чуть позже.",
    },
}

STAFF_STATUS_LABEL = {
    STATUS_ACCEPTED: "✅ Qabul qilindi",
    STATUS_REJECTED: "❌ Rad etildi",
    STATUS_CALLED: "📞 Qo'ng'iroq qilindi",
    STATUS_CLOSED: "🔒 Yopildi",
}
_ACTIONS = {"acc": STATUS_ACCEPTED, "rej": STATUS_REJECTED, "call": STATUS_CALLED, "close": STATUS_CLOSED}


def tr(key: str, lang: str, **kwargs: object) -> str:
    text = TEXTS[key]["ru" if lang == "ru" else "uz"]
    return text.format(**kwargs) if kwargs else text


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


def _options_kb(options: list[str], prefix: str, per_row: int) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for idx, label in enumerate(options):
        if idx % per_row == 0:
            rows.append([])
        rows[-1].append(InlineKeyboardButton(text=label, callback_data=f"{prefix}:{idx}"))
    return InlineKeyboardMarkup(inline_keyboard=rows)


def staff_card_kb(request_id: int, status: str) -> InlineKeyboardMarkup | None:
    """Buttons on the lawyer's card for the request's current status."""
    if status == "new":
        rows = [
            [
                InlineKeyboardButton(text="✅ Qabul qilaman", callback_data=f"lreq:acc:{request_id}"),
                InlineKeyboardButton(text="❌ Rad etaman", callback_data=f"lreq:rej:{request_id}"),
            ],
            [InlineKeyboardButton(text="📞 Qo'ng'iroq qildim", callback_data=f"lreq:call:{request_id}")],
        ]
    elif status in (STATUS_ACCEPTED, STATUS_CALLED):
        rows = [
            [InlineKeyboardButton(text="📞 Qo'ng'iroq qildim", callback_data=f"lreq:call:{request_id}")],
            [InlineKeyboardButton(text="🔒 Yopish", callback_data=f"lreq:close:{request_id}")],
        ]
    else:
        return None
    return InlineKeyboardMarkup(inline_keyboard=rows)


def format_staff_card(
    request: LawyerRequest, user: User, price: str | None = None, extra_files: int = 0
) -> str:
    name = html.escape(user.full_name or "Noma'lum")
    files = len(decode_attachments(request.attachments)) + extra_files
    price_line = f"<b>Narx:</b> {html.escape(price)} — to'lov kutilmoqda\n" if price else ""
    return (
        f"👤 <b>YANGI MUROJAAT №{request.id}</b>\n\n"
        f"<b>Mijoz:</b> <a href=\"tg://user?id={user.telegram_id}\">{name}</a>\n"
        f"<b>Telefon:</b> {html.escape(user.phone_number or '—')}\n"
        f"<b>Hudud:</b> {html.escape(request.region)}\n"
        f"<b>Aloqa:</b> {html.escape(request.contact_time)}\n"
        f"<b>Ilovalar:</b> {files} ta\n"
        f"{price_line}\n"
        f"<b>Ish mazmuni:</b>\n{html.escape(request.summary)}"
    )


async def staff_chat_ids(session: AsyncSession) -> list[int]:
    """Where request cards go: notification groups, else the lawyer(s) directly."""
    groups = await AccessService.get_active_group_ids(session)
    if groups:
        return groups
    return sorted(await AccessService.get_active_lawyer_ids(session))


async def is_staff(session: AsyncSession, telegram_id: int) -> bool:
    if await AccessService.is_lawyer(session, telegram_id):
        return True
    return telegram_id in await AccessService.get_active_admin_ids(session)


# --- client flow ------------------------------------------------------------


def lawyer_webapp_url() -> str:
    """Address of the Mini App request form, or "" when the server has no public https address."""
    base = settings.webapp_base_url
    return f"{base}{WEBAPP_PATH}" if base else ""


def webapp_entry_kb(url: str, lang: str) -> InlineKeyboardMarkup:
    """Open the form in the Mini App, or answer in the chat where Mini Apps do not open."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=tr("open_form", lang), web_app=WebAppInfo(url=url))],
            [InlineKeyboardButton(text=tr("chat_instead", lang), callback_data="lreq:chat")],
        ]
    )


async def start_request(message: Message, state: FSMContext, user: User | None) -> None:
    lang = _lang(user)
    if not user or not user.phone_number:
        await message.answer(t("phone_required", lang), reply_markup=phone_request_kb(lang))
        return
    url = lawyer_webapp_url()
    # Telegram allows Mini App buttons in private chats only
    if url and message.chat.type == "private":
        await state.clear()
        await message.answer(tr("webapp_intro", lang), reply_markup=webapp_entry_kb(url, lang))
        return
    await start_chat_flow(message, state, user)


async def start_chat_flow(message: Message, state: FSMContext, user: User) -> None:
    """The step-by-step request in the chat (also the fallback where Mini Apps do not open)."""
    lang = _lang(user)
    await state.clear()
    saved = match_region(user.region, REGIONS["uz"])
    if saved is None:
        await ask_region(message, state, lang)
        return
    region = REGIONS[lang][saved]
    change_kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=tr("change_region", lang), callback_data="lreq:region")]]
    )
    await message.answer(f"{tr('ask_region', lang)}\n<b>{html.escape(region)}</b>", reply_markup=change_kb)
    await after_region(message, state, lang, saved)


async def ask_region(message: Message, state: FSMContext, lang: str) -> None:
    await state.set_state(LawyerRequestStates.waiting_region)
    await message.answer(tr("ask_region", lang), reply_markup=_options_kb(REGIONS[lang], "lreq_reg", 2))


def offers_office(region_idx: int) -> bool:
    return REGIONS["uz"][region_idx] in OFFICE_REGIONS


async def after_region(message: Message, state: FSMContext, lang: str, region_idx: int) -> None:
    """Ask phone or office where there is an office; elsewhere it is a phone consultation."""
    await state.update_data(region=REGIONS[lang][region_idx], visit="phone", parts=[], attachments=[])
    if offers_office(region_idx):
        await state.set_state(LawyerRequestStates.waiting_format)
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=VISIT_LABELS[v][lang], callback_data=f"lreq_fmt:{v}")]
                for v in ("phone", "office")
            ]
        )
        await message.answer(tr("ask_format", lang), reply_markup=kb)
        return
    await state.set_state(LawyerRequestStates.waiting_summary)
    await message.answer(tr("ask_summary", lang))


@router.callback_query(LawyerRequestStates.waiting_format, F.data.startswith("lreq_fmt:"))
async def handle_format(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    await callback.answer()
    visit = (callback.data or "").split(":", 1)[1]
    if visit not in VISIT_LABELS or not isinstance(callback.message, Message):
        return
    lang = _lang(user)
    await state.update_data(visit=visit)
    await state.set_state(LawyerRequestStates.waiting_summary)
    await callback.message.edit_text(f"{tr('ask_format', lang)}\n<b>{VISIT_LABELS[visit][lang]}</b>")
    await callback.message.answer(tr("ask_summary", lang))


@router.callback_query(
    StateFilter(LawyerRequestStates.waiting_format, LawyerRequestStates.waiting_summary),
    F.data == "lreq:region",
)
async def handle_change_region(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=None)
        await ask_region(callback.message, state, _lang(user))


@router.message(F.chat.type == "private", Command("murojaat"))
@router.message(F.chat.type == "private", F.text.in_(set(MENU_LAWYER.values())))
async def handle_request_entry(message: Message, state: FSMContext, user: User | None = None) -> None:
    await start_request(message, state, user)


@router.callback_query(F.data == "lreq:start")
async def handle_request_start_callback(
    callback: CallbackQuery, state: FSMContext, user: User | None = None
) -> None:
    await callback.answer()
    if isinstance(callback.message, Message):
        await start_request(callback.message, state, user)


@router.callback_query(F.data == "lreq:chat")
async def handle_chat_fallback(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    await callback.answer()
    if not isinstance(callback.message, Message):
        return
    lang = _lang(user)
    if not user or not user.phone_number:
        await callback.message.answer(t("phone_required", lang), reply_markup=phone_request_kb(lang))
        return
    await callback.message.edit_reply_markup(reply_markup=None)
    await start_chat_flow(callback.message, state, user)


@router.callback_query(LawyerRequestStates.waiting_region, F.data.startswith("lreq_reg:"))
async def handle_region(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    await callback.answer()
    lang = _lang(user)
    raw = (callback.data or "").split(":", 1)[1]
    regions = REGIONS[lang]
    if not raw.isdigit() or int(raw) >= len(regions) or not isinstance(callback.message, Message):
        return
    region = regions[int(raw)]
    await remember_region(session, user, REGIONS["uz"][int(raw)])
    await callback.message.edit_text(f"{tr('ask_region', lang)}\n<b>{html.escape(region)}</b>")
    await after_region(callback.message, state, lang, int(raw))


@router.message(LawyerRequestStates.waiting_summary)
async def handle_summary_part(
    message: Message, state: FSMContext, bot: Bot, user: User | None = None
) -> None:
    lang = _lang(user)
    data = await state.get_data()
    parts: list[str] = list(data.get("parts") or [])
    attachments: list[list[str]] = list(data.get("attachments") or [])

    new_file: Attachment | None = None
    if message.photo:
        new_file = ("photo", message.photo[-1].file_id)
    elif message.document:
        new_file = ("document", message.document.file_id)
    if new_file:
        if len(attachments) >= MAX_ATTACHMENTS:
            await message.answer(tr("too_many_files", lang), reply_markup=_next_kb(lang))
            return
        attachments.append(list(new_file))

    text = message.text or message.caption or ""
    if message.voice:
        text = await transcribe_voice(bot, message.voice.file_id, lang)
    if text.strip():
        parts.append(text.strip())

    if not new_file and not text.strip():
        await message.answer(tr("need_summary", lang))
        return
    await state.update_data(parts=parts, attachments=attachments)
    await message.answer(tr("got_part", lang), reply_markup=_next_kb(lang))


def _next_kb(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=tr("next", lang), callback_data="lreq:next")]]
    )


@router.callback_query(LawyerRequestStates.waiting_summary, F.data == "lreq:next")
async def handle_summary_done(
    callback: CallbackQuery, state: FSMContext, user: User | None = None
) -> None:
    await callback.answer()
    if not isinstance(callback.message, Message):
        return
    lang = _lang(user)
    if not (await state.get_data()).get("parts"):
        await callback.message.answer(tr("need_summary", lang))
        return
    await callback.message.edit_reply_markup(reply_markup=None)
    await state.set_state(LawyerRequestStates.waiting_contact_time)
    await callback.message.answer(
        tr("ask_contact_time", lang), reply_markup=_options_kb(CONTACT_TIMES[lang], "lreq_time", 1)
    )


@router.callback_query(LawyerRequestStates.waiting_contact_time, F.data.startswith("lreq_time:"))
async def handle_contact_time(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
    user: User | None = None,
) -> None:
    await callback.answer()
    if not user or not isinstance(callback.message, Message):
        return
    lang = _lang(user)
    raw = (callback.data or "").split(":", 1)[1]
    options = CONTACT_TIMES[lang]
    if not raw.isdigit() or int(raw) >= len(options):
        return
    data = await state.get_data()
    await state.clear()
    await callback.message.edit_reply_markup(reply_markup=None)

    summary = "\n\n".join(str(p) for p in data.get("parts") or [])[:MAX_SUMMARY]
    attachments = [(str(k), str(f)) for k, f in data.get("attachments") or []]
    region = str(data.get("region") or "—")
    visit = "office" if data.get("visit") == "office" else "phone"
    try:
        request, reply, keyboard = await submit_request(
            bot,
            session,
            user,
            lang=lang,
            region=region,
            visit=visit,
            contact_choice=options[int(raw)],
            summary=summary,
            attachments=attachments,
        )
    except Exception as e:  # noqa: BLE001
        logger.error("Lawyer request submission failed: %s", e)
        await callback.message.answer(tr("failed", lang))
        return

    await callback.message.answer(reply, reply_markup=keyboard)
    await log_request(session, user, request)


async def create_request(
    bot: Bot,
    session: AsyncSession,
    user: User,
    *,
    lang: str,
    region: str,
    visit: str,
    contact_choice: str,
    summary: str,
    attachments: Sequence[Attachment] = (),
    uploads: Sequence[Upload] = (),
) -> tuple[LawyerRequest, Service | None, str | None]:
    """Save the request and send its card to the lawyers.

    Shared by the chat flow and the Mini App form, so both make the same record and card.
    Returns the request, the paid service it falls under (if any) and that service's price text.
    """
    visit = "office" if visit == "office" else "phone"
    await sync_catalog(session)
    services = await PaymentService.get_active_services(session)
    service = pick_request_service(services, region, office=visit == "office")
    price = PaymentService.format_service_price(service.price) if service else None
    request = await LawyerRequestService.create(
        session,
        user_id=user.id,
        region=region,
        summary=summary[:MAX_SUMMARY],
        # the visit format rides in contact_time so every place that shows it (card, CRM) shows both
        contact_time=f"{VISIT_LABELS[visit][lang]} · {contact_choice}",
        attachments=attachments,
    )
    await deliver_to_staff(bot, session, request, user, price, uploads=uploads)
    return request, service, price


async def submit_request(
    bot: Bot,
    session: AsyncSession,
    user: User,
    *,
    lang: str,
    region: str,
    visit: str,
    contact_choice: str,
    summary: str,
    attachments: Sequence[Attachment] = (),
) -> tuple[LawyerRequest, str, InlineKeyboardMarkup | None]:
    """The chat flow: save and deliver the request, then build the reply with payment buttons."""
    request, service, price = await create_request(
        bot,
        session,
        user,
        lang=lang,
        region=region,
        visit=visit,
        contact_choice=contact_choice,
        summary=summary,
        attachments=attachments,
    )
    reply = tr("sent", lang, id=request.id)
    if service and price:
        reply += tr("pay", lang, price=html.escape(price))
    org = await OrgSettingsService.get_settings(session)
    if is_off_hours(org.working_hours):
        reply += tr("off_hours", lang, hours=html.escape(org.working_hours))
    keyboard = payment_methods_kb(service.id, lang) if service else None
    return request, reply, keyboard


async def log_request(session: AsyncSession, user: User, request: LawyerRequest) -> None:
    """Record the request in the client's chat history (CRM)."""
    await ChatService.log_message(
        session=session,
        user_id=user.id,
        telegram_id=user.telegram_id,
        sender_type="user",
        text=f"👤 Huquqshunosga murojaat №{request.id}: {request.summary[:500]}",
    )


async def deliver_to_staff(
    bot: Bot,
    session: AsyncSession,
    request: LawyerRequest,
    user: User,
    price: str | None = None,
    uploads: Sequence[Upload] = (),
) -> int:
    """Send the request card (and attachments) to staff chats. Returns successful deliveries.

    ``uploads`` are files sent from the Mini App: the first chat gets the bytes, the others get
    Telegram's file id, and those ids are saved on the request like files sent in the chat.
    """
    card = format_staff_card(request, user, price, extra_files=len(uploads))
    keyboard = staff_card_kb(request.id, request.status)
    caption = f"📎 Murojaat №{request.id}"
    upload_ids: list[str | None] = [None] * len(uploads)
    delivered = 0
    for chat_id in await staff_chat_ids(session):
        try:
            await bot.send_message(chat_id=chat_id, text=card, reply_markup=keyboard)
            for kind, file_id in decode_attachments(request.attachments):
                if kind == "photo":
                    await bot.send_photo(chat_id=chat_id, photo=file_id, caption=caption)
                else:
                    await bot.send_document(chat_id=chat_id, document=file_id, caption=caption)
            for idx, (name, content) in enumerate(uploads):
                known = upload_ids[idx]
                document: str | BufferedInputFile = known or BufferedInputFile(content, filename=name)
                sent = await bot.send_document(chat_id=chat_id, document=document, caption=caption)
                new_id = getattr(getattr(sent, "document", None), "file_id", None)
                if known is None and isinstance(new_id, str):
                    upload_ids[idx] = new_id
            delivered += 1
        except Exception as e:  # noqa: BLE001
            logger.warning("Could not deliver lawyer request #%d to %s: %s", request.id, chat_id, e)
    if not delivered:
        logger.error("Lawyer request #%d was not delivered to any staff chat", request.id)
    saved = [("document", file_id) for file_id in upload_ids if file_id]
    if saved:
        request.attachments = encode_attachments([*decode_attachments(request.attachments), *saved])
        await session.commit()
    if len(saved) < len(uploads):
        logger.warning(
            "Lawyer request #%d: %d of %d files not delivered",
            request.id,
            len(uploads) - len(saved),
            len(uploads),
        )
    return delivered


# --- lawyer side ------------------------------------------------------------


@router.callback_query(F.data.regexp(r"^lreq:(acc|rej|call|close):\d+$"))
async def handle_staff_action(
    callback: CallbackQuery, session: AsyncSession, bot: Bot
) -> None:
    if not callback.data or not callback.from_user:
        return
    if not await is_staff(session, callback.from_user.id):
        await callback.answer("Faqat huquqshunos uchun.", show_alert=True)
        return
    _, action, raw_id = callback.data.split(":")
    request = await LawyerRequestService.get(session, int(raw_id))
    if not request:
        await callback.answer("Murojaat topilmadi.", show_alert=True)
        return
    status = _ACTIONS[action]
    await LawyerRequestService.set_status(
        session, request, status, handled_by=callback.from_user.full_name
    )
    await callback.answer(STAFF_STATUS_LABEL[status])

    if isinstance(callback.message, Message) and callback.message.text is not None:
        stamp = f"\n\n<b>Holat:</b> {STAFF_STATUS_LABEL[status]} — {html.escape(callback.from_user.full_name)}"
        try:
            await callback.message.edit_text(
                callback.message.html_text.split("\n\n<b>Holat:</b>")[0] + stamp,
                reply_markup=staff_card_kb(request.id, status),
            )
        except Exception as e:  # noqa: BLE001
            logger.debug("Could not update lawyer card: %s", e)

    await notify_client_status(bot, session, request)


async def notify_client_status(bot: Bot, session: AsyncSession, request: LawyerRequest) -> bool:
    """Tell the client about an accepted/rejected/closed request. Returns True if sent."""
    client_key = {
        STATUS_ACCEPTED: "status_accepted",
        STATUS_REJECTED: "status_rejected",
        STATUS_CLOSED: "status_closed",
    }.get(request.status)
    if not client_key:
        return False
    client = await session.get(User, request.user_id)
    if not client or client.platform != "telegram":
        return False
    try:
        await bot.send_message(client.telegram_id, tr(client_key, client.language, id=request.id))
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not notify client about request #%d: %s", request.id, e)
        return False

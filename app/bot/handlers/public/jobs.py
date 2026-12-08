"""Jobish section (F8): resumes, vacancies, moderation, search and mutual-consent contacts.

Callback data (prefix ``job:``), kinds shortened to ``r`` (resume) / ``v`` (vacancy):
- ``job:home`` · ``job:mine`` · ``job:close:<post>``
- creating: ``job:new:<k>`` → ``job:agree:<k>`` → ``job:f:<i>`` → ``job:r:<i>`` → ``job:submit``
- moderation: ``job:mod:ok:<post>`` · ``job:mod:no:<post>`` → ``job:rej:<post>:<code>``
- search: ``job:find:<k>`` → ``job:fr:<k>:<r>`` → ``job:p:<k>:<r>:<f>:<offset>`` (``a`` = all)
- contacts: ``job:c:<post>`` → owner ``job:ca:<req>`` / ``job:cd:<req>``
- complaints: ``job:cmp:<post>`` → ``job:cr:<post>:<code>``
"""

import html
import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.public.lawyer_request import is_staff, staff_chat_ids
from app.bot.i18n import t
from app.bot.keyboards.keyboards import phone_request_kb
from app.db.models.jobs import (
    KIND_RESUME,
    KIND_VACANCY,
    POST_ACTIVE,
    POST_PENDING,
    POST_REJECTED,
    JobPost,
)
from app.db.models.user import User
from app.services import job_service as js

logger = logging.getLogger(__name__)

router = Router(name="jobs_router")
router.message.filter(F.chat.type == "private")

KIND_BY_CODE = {"r": KIND_RESUME, "v": KIND_VACANCY}
CODE_BY_KIND = {kind: code for code, kind in KIND_BY_CODE.items()}

RULES = (
    "💼 <b>Jobish — ish yoki xodim topish</b>\n\n"
    "Ish qidirsangiz — rezyume yarating. Xodim kerak bo'lsa — vakansiya joylang. Hammasi bepul.\n\n"
    "<b>Qoidalar:</b>\n"
    "• Har bir e'lon moderatsiyadan o'tadi; qoidaga zid e'lon chiqmaydi.\n"
    "• Telefon raqamingiz e'londa ko'rinmaydi: ikki tomon rozi bo'lgandagina ochiladi.\n"
    "• Ishga joylash uchun oldindan pul (garov, hujjat puli va h.k.) so'rash taqiqlangan.\n"
    "• Firibgarlik yoki haqoratli e'lon ustidan shikoyat qilishingiz mumkin."
)

REJECT_REASONS: dict[str, str] = {
    "rules": "Qoidalarga zid",
    "incomplete": "Ma'lumot to'liq emas",
    "prepay": "Oldindan pul so'ralgan",
    "dup": "Takroriy e'lon",
}


class JobStates(StatesGroup):
    waiting_title = State()
    waiting_field = State()
    waiting_region = State()
    waiting_salary = State()
    waiting_description = State()
    confirm = State()


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("📄 Rezyume yaratish", "job:new:r"), _btn("📢 Vakansiya joylash", "job:new:v")],
            [_btn("🔎 Vakansiyalar", "job:find:v"), _btn("🔎 Rezyumelar", "job:find:r")],
            [_btn("🗂 Mening e'lonlarim", "job:mine")],
        ]
    )


def _options_kb(options: tuple[str, ...], prefix: str, all_option: str | None = None) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if all_option is not None:
        rows.append([_btn("🌐 Barchasi", f"{prefix}:a")])
    for i in range(0, len(options), 2):
        rows.append([_btn(label, f"{prefix}:{i + j}") for j, label in enumerate(options[i : i + 2])])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def moderation_kb(post_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[_btn("✅ Tasdiqlash", f"job:mod:ok:{post_id}"), _btn("❌ Rad etish", f"job:mod:no:{post_id}")]]
    )


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


def _index(data: str | None) -> int:
    return int((data or "").rsplit(":", 1)[1])


def _pick(options: tuple[str, ...], raw: str) -> str | None:
    """``a`` → None (all), otherwise the option at that index."""
    if raw == "a":
        return None
    idx = int(raw)
    return options[idx] if 0 <= idx < len(options) else None


async def _reply(callback: CallbackQuery, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
    if isinstance(callback.message, Message):
        await callback.message.answer(text, reply_markup=markup)
    await callback.answer()


async def _safe_send(bot: Bot, chat_id: int, text: str, markup: InlineKeyboardMarkup | None = None) -> bool:
    try:
        await bot.send_message(chat_id, text, reply_markup=markup)
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("Jobish: could not send to %s: %s", chat_id, e)
        return False


async def send_to_moderation(bot: Bot, session: AsyncSession, post: JobPost, note: str = "") -> int:
    owner = await session.get(User, post.owner_user_id)
    author = js.contact_line(owner) if owner else "—"
    text = f"🛂 <b>Jobish: e'lon №{post.id} moderatsiyaga</b>{note}\nMuallif: {author}\n\n{js.format_post(post)}"
    delivered = 0
    for chat_id in await staff_chat_ids(session):
        delivered += await _safe_send(bot, chat_id, text, moderation_kb(post.id))
    return delivered


# ---------------------------------------------------------------- menu


@router.message(Command("jobish"))
async def handle_jobs_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(RULES, reply_markup=menu_kb())


@router.callback_query(F.data == "job:home")
async def cb_home(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await _reply(callback, RULES, menu_kb())


# ---------------------------------------------------------------- creating a post


@router.callback_query(F.data.regexp(r"^job:new:[rv]$"))
async def cb_new(callback: CallbackQuery) -> None:
    code = (callback.data or "")[-1]
    what = "rezyume" if code == "r" else "vakansiya"
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[_btn("✅ Roziman, boshlash", f"job:agree:{code}"), _btn("◀️ Orqaga", "job:home")]]
    )
    await _reply(callback, f"{RULES}\n\nQoidalarga rozimisiz? Keyin {what} ma'lumotlarini so'rayman.", kb)


@router.callback_query(F.data.regexp(r"^job:agree:[rv]$"))
async def cb_agree(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    if not user.phone_number:
        lang = _lang(user)
        if isinstance(callback.message, Message):
            await callback.message.answer(t("phone_required", lang), reply_markup=phone_request_kb(lang))
        await callback.answer()
        return
    kind = KIND_BY_CODE[(callback.data or "")[-1]]
    await state.clear()
    await state.set_state(JobStates.waiting_title)
    await state.update_data(kind=kind)
    question = "Qaysi lavozimda ishlamoqchisiz?" if kind == KIND_RESUME else "Qaysi lavozimga xodim kerak?"
    await _reply(callback, f"1/5. {question}\n(masalan: «Sotuvchi», «Buxgalter», «Haydovchi»)")


@router.message(JobStates.waiting_title, F.text)
async def handle_title(message: Message, state: FSMContext) -> None:
    title = js.clean_line(message.text or "", js.TITLE_MAX)
    if len(title) < 2:
        await message.answer("Lavozimni yozing (kamida 2 belgi).")
        return
    await state.update_data(title=title)
    await state.set_state(JobStates.waiting_field)
    await message.answer("2/5. Sohani tanlang:", reply_markup=_options_kb(js.FIELDS, "job:f"))


@router.callback_query(JobStates.waiting_field, F.data.regexp(r"^job:f:\d+$"))
async def cb_field(callback: CallbackQuery, state: FSMContext) -> None:
    field = _pick(js.FIELDS, str(_index(callback.data)))
    if field is None:
        await callback.answer()
        return
    await state.update_data(field=field)
    await state.set_state(JobStates.waiting_region)
    await _reply(callback, f"Soha: {html.escape(field)}\n\n3/5. Hududni tanlang:", _options_kb(js.REGIONS, "job:r"))


@router.callback_query(JobStates.waiting_region, F.data.regexp(r"^job:r:\d+$"))
async def cb_region(callback: CallbackQuery, state: FSMContext) -> None:
    region = _pick(js.REGIONS, str(_index(callback.data)))
    if region is None:
        await callback.answer()
        return
    data = await state.update_data(region=region)
    await state.set_state(JobStates.waiting_salary)
    hint = "Qancha maosh kutasiz?" if data.get("kind") == KIND_RESUME else "Qancha maosh taklif qilasiz?"
    await _reply(callback, f"Hudud: {html.escape(region)}\n\n4/5. {hint}\n(masalan: «5–7 mln so'm», «kelishiladi»)")


@router.message(JobStates.waiting_salary, F.text)
async def handle_salary(message: Message, state: FSMContext) -> None:
    salary = js.clean_line(message.text or "", js.SALARY_MAX)
    if not salary:
        await message.answer("Maoshni yozing yoki «kelishiladi» deb yozing.")
        return
    data = await state.update_data(salary=salary)
    await state.set_state(JobStates.waiting_description)
    if data.get("kind") == KIND_RESUME:
        hint = "O'zingiz haqingizda yozing: tajriba, ko'nikmalar, ma'lumot, ish vaqti."
    else:
        hint = "Vakansiya haqida yozing: vazifalar, talablar, ish vaqti, sharoitlar, kompaniya."
    await message.answer(f"5/5. {hint}\n({js.DESCRIPTION_MIN}–{js.DESCRIPTION_MAX} belgi)")


@router.message(JobStates.waiting_description, F.text)
async def handle_description(message: Message, state: FSMContext) -> None:
    description = (message.text or "").strip()
    if len(description) < js.DESCRIPTION_MIN:
        await message.answer(f"Biroz batafsilroq yozing (kamida {js.DESCRIPTION_MIN} belgi).")
        return
    data = await state.update_data(description=description[: js.DESCRIPTION_MAX])
    await state.set_state(JobStates.confirm)
    preview = JobPost(
        owner_user_id=0,
        kind=data["kind"],
        title=data["title"],
        field=data["field"],
        region=data["region"],
        salary=data["salary"],
        description=data["description"],
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[
            [_btn("📤 Moderatsiyaga yuborish", "job:submit")],
            [_btn("✏️ Qaytadan", f"job:agree:{CODE_BY_KIND[data['kind']]}"), _btn("❌ Bekor qilish", "job:home")],
        ]
    )
    await message.answer(f"👀 <b>Ko'rib chiqing:</b>\n\n{js.format_post(preview)}", reply_markup=kb)


@router.callback_query(JobStates.confirm, F.data == "job:submit")
async def cb_submit(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    if user is None:
        await callback.answer()
        return
    data = await state.get_data()
    await state.clear()
    try:
        draft = js.PostDraft(
            kind=data["kind"],
            title=data["title"],
            field=data["field"],
            region=data["region"],
            salary=data["salary"],
            description=data["description"],
        )
    except KeyError:
        await _reply(callback, "Ma'lumotlar topilmadi, qaytadan boshlang.", menu_kb())
        return
    result = await js.create_post(session, user, draft)
    if result == "prepay":
        await _reply(
            callback,
            "⛔️ E'lon qabul qilinmadi: ishga joylash uchun oldindan pul so'rash taqiqlangan. "
            "Matnni o'zgartirib, qaytadan yuboring.",
            menu_kb(),
        )
        return
    if result == "limit":
        await _reply(
            callback,
            f"Sizda {js.MAX_OPEN_POSTS} ta ochiq e'lon bor. Yangisini qo'shish uchun avval birini yoping.",
            InlineKeyboardMarkup(inline_keyboard=[[_btn("🗂 Mening e'lonlarim", "job:mine")]]),
        )
        return
    assert isinstance(result, JobPost)
    await send_to_moderation(bot, session, result)
    await _reply(
        callback,
        f"✅ E'lon №{result.id} moderatsiyaga yuborildi. Tasdiqlangach, sizga xabar beraman.",
        menu_kb(),
    )


# ---------------------------------------------------------------- moderation


@router.callback_query(F.data.regexp(r"^job:mod:(ok|no):\d+$"))
async def cb_moderate(callback: CallbackQuery, session: AsyncSession, bot: Bot) -> None:
    if not callback.from_user or not await is_staff(session, callback.from_user.id):
        await callback.answer("Faqat moderator uchun.", show_alert=True)
        return
    _, _, action, raw_id = (callback.data or "").split(":")
    post = await js.get_post(session, int(raw_id))
    if post is None or post.status != POST_PENDING:
        await callback.answer("E'lon allaqachon ko'rib chiqilgan.", show_alert=True)
        return
    if action == "no":
        rows = [[_btn(label, f"job:rej:{post.id}:{code}")] for code, label in REJECT_REASONS.items()]
        if isinstance(callback.message, Message):
            await callback.message.edit_reply_markup(reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        await callback.answer("Sababni tanlang")
        return
    await js.moderate(session, post, True, callback.from_user.full_name)
    await _finish_moderation(callback, bot, session, post, "✅ Tasdiqlandi")


@router.callback_query(F.data.regexp(r"^job:rej:\d+:[a-z]+$"))
async def cb_reject(callback: CallbackQuery, session: AsyncSession, bot: Bot) -> None:
    if not callback.from_user or not await is_staff(session, callback.from_user.id):
        await callback.answer("Faqat moderator uchun.", show_alert=True)
        return
    _, _, raw_id, code = (callback.data or "").split(":")
    post = await js.get_post(session, int(raw_id))
    if post is None or post.status != POST_PENDING or code not in REJECT_REASONS:
        await callback.answer("E'lon allaqachon ko'rib chiqilgan.", show_alert=True)
        return
    await js.moderate(session, post, False, callback.from_user.full_name, REJECT_REASONS[code])
    await _finish_moderation(callback, bot, session, post, f"❌ Rad etildi: {REJECT_REASONS[code]}")


async def _finish_moderation(
    callback: CallbackQuery, bot: Bot, session: AsyncSession, post: JobPost, label: str
) -> None:
    name = html.escape(callback.from_user.full_name if callback.from_user else "")
    if isinstance(callback.message, Message) and callback.message.text is not None:
        try:
            await callback.message.edit_text(f"{callback.message.html_text}\n\n<b>Holat:</b> {label} — {name}")
        except Exception as e:  # noqa: BLE001
            logger.debug("Could not update moderation card: %s", e)
    await callback.answer(label)
    owner = await session.get(User, post.owner_user_id)
    if owner is None or owner.platform != "telegram":
        return
    if post.status == POST_PENDING:
        return
    if post.reject_reason:
        text = f"❌ E'loningiz №{post.id} «{html.escape(post.title)}» rad etildi.\nSabab: {html.escape(post.reject_reason)}"
    else:
        text = f"✅ E'loningiz №{post.id} «{html.escape(post.title)}» tasdiqlandi va qidiruvda ko'rinadi."
    await _safe_send(bot, owner.telegram_id, text)


# ---------------------------------------------------------------- search


@router.callback_query(F.data.regexp(r"^job:find:[rv]$"))
async def cb_find(callback: CallbackQuery) -> None:
    code = (callback.data or "")[-1]
    await _reply(callback, "📍 Qaysi hudud bo'yicha qidiramiz?", _options_kb(js.REGIONS, f"job:fr:{code}", "all"))


@router.callback_query(F.data.regexp(r"^job:fr:[rv]:(a|\d+)$"))
async def cb_find_region(callback: CallbackQuery) -> None:
    _, _, code, region = (callback.data or "").split(":")
    await _reply(callback, "🏷 Qaysi soha?", _options_kb(js.FIELDS, f"job:p:{code}:{region}", "all"))


def _page_kb(post: JobPost, base: str, offset: int, total: int) -> InlineKeyboardMarkup:
    nav: list[InlineKeyboardButton] = []
    if offset > 0:
        nav.append(_btn("⬅️", f"{base}:{offset - 1}"))
    if offset + 1 < total:
        nav.append(_btn("➡️ Keyingi", f"{base}:{offset + 1}"))
    rows = [[_btn("🤝 Bog'lanish so'rash", f"job:c:{post.id}"), _btn("⚠️ Shikoyat", f"job:cmp:{post.id}")]]
    if nav:
        rows.append(nav)
    rows.append([_btn("🏠 Jobish menyusi", "job:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.callback_query(F.data.regexp(r"^job:p:[rv]:(a|\d+):(a|\d+)(:\d+)?$"))
async def cb_page(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    parts = (callback.data or "").split(":")
    code, raw_region, raw_field = parts[2], parts[3], parts[4]
    offset = int(parts[5]) if len(parts) > 5 else 0
    region = _pick(js.REGIONS, raw_region)
    field = _pick(js.FIELDS, raw_field)
    post, total = await js.search(session, KIND_BY_CODE[code], user.id, region, field, offset)
    if post is None:
        what = "vakansiya" if code == "v" else "rezyume"
        await _reply(callback, f"Bu filtr bo'yicha {what} topilmadi.", menu_kb())
        return
    base = f"job:p:{code}:{raw_region}:{raw_field}"
    text = f"{offset + 1}/{total}\n\n{js.format_post(post)}"
    if isinstance(callback.message, Message) and len(parts) > 5:
        try:
            await callback.message.edit_text(text, reply_markup=_page_kb(post, base, offset, total))
            await callback.answer()
            return
        except Exception as e:  # noqa: BLE001
            logger.debug("Could not edit Jobish page: %s", e)
    await _reply(callback, text, _page_kb(post, base, offset, total))


# ---------------------------------------------------------------- contacts


@router.callback_query(F.data.regexp(r"^job:c:\d+$"))
async def cb_contact(callback: CallbackQuery, session: AsyncSession, bot: Bot, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    if not user.phone_number:
        lang = _lang(user)
        if isinstance(callback.message, Message):
            await callback.message.answer(t("phone_required", lang), reply_markup=phone_request_kb(lang))
        await callback.answer()
        return
    code, request = await js.request_contact(session, user, _index(callback.data))
    if code == "own":
        await callback.answer("Bu sizning e'loningiz.", show_alert=True)
        return
    if code == "exists":
        await callback.answer("So'rov allaqachon yuborilgan.", show_alert=True)
        return
    if code != "ok" or request is None:
        await callback.answer("E'lon topilmadi yoki yopilgan.", show_alert=True)
        return
    post = await js.get_post(session, request.post_id)
    owner = await session.get(User, post.owner_user_id) if post else None
    if post is None or owner is None or owner.platform != "telegram":
        await callback.answer("E'lon egasiga yetkazib bo'lmadi.", show_alert=True)
        return
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[_btn("✅ Kontaktni ochish", f"job:ca:{request.id}"), _btn("❌ Rad etish", f"job:cd:{request.id}")]]
    )
    name = html.escape(user.full_name or "Foydalanuvchi")
    sent = await _safe_send(
        bot,
        owner.telegram_id,
        f"🤝 <b>{name}</b> «{html.escape(post.title)}» (№{post.id}) e'loningiz bilan qiziqdi.\n"
        "Kontaktni ochsangiz, ikkalangizga bir-biringizning raqami yuboriladi.",
        kb,
    )
    if not sent:
        await callback.answer("E'lon egasiga yetkazib bo'lmadi.", show_alert=True)
        return
    await callback.answer("So'rov yuborildi. E'lon egasi rozi bo'lsa, raqamlar ochiladi.", show_alert=True)


@router.callback_query(F.data.regexp(r"^job:c[ad]:\d+$"))
async def cb_contact_answer(
    callback: CallbackQuery, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    if user is None:
        await callback.answer()
        return
    accept = (callback.data or "").startswith("job:ca:")
    result = await js.answer_contact(session, user, _index(callback.data), accept)
    if result is None:
        await callback.answer("So'rov topilmadi yoki javob berilgan.", show_alert=True)
        return
    request, post = result
    requester = await session.get(User, request.requester_user_id)
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception as e:  # noqa: BLE001
            logger.debug("Could not clear contact buttons: %s", e)
    if requester is None:
        await callback.answer()
        return
    title = html.escape(post.title)
    if accept:
        await _safe_send(bot, user.telegram_id, f"✅ Kontakt ochildi («{title}»):\n{js.contact_line(requester)}")
        await _safe_send(
            bot, requester.telegram_id, f"✅ «{title}» e'loni egasi rozi bo'ldi:\n{js.contact_line(user)}"
        )
        await callback.answer("Kontakt ochildi")
    else:
        await _safe_send(bot, requester.telegram_id, f"«{title}» e'loni egasi hozircha bog'lanishni xohlamadi.")
        await callback.answer("Rad etildi")


# ---------------------------------------------------------------- complaints


@router.callback_query(F.data.regexp(r"^job:cmp:\d+$"))
async def cb_complaint_menu(callback: CallbackQuery) -> None:
    post_id = _index(callback.data)
    rows = [[_btn(label, f"job:cr:{post_id}:{code}")] for code, label in js.COMPLAINT_REASONS.items()]
    await _reply(callback, "⚠️ Shikoyat sababini tanlang:", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.regexp(r"^job:cr:\d+:[a-z]+$"))
async def cb_complaint(callback: CallbackQuery, session: AsyncSession, bot: Bot, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    _, _, raw_id, reason = (callback.data or "").split(":")
    count = await js.complain(session, user, int(raw_id), reason)
    if count is None:
        await callback.answer("Shikoyat qabul qilinmadi (allaqachon yuborilgan bo'lishi mumkin).", show_alert=True)
        return
    post = await js.get_post(session, int(raw_id))
    if post is not None and post.status == POST_PENDING:
        await send_to_moderation(
            bot, session, post, f"\n⚠️ Shikoyatlar: {count} ta (oxirgisi: {js.COMPLAINT_REASONS[reason]})"
        )
    await callback.answer("Rahmat, shikoyat moderatorga yuborildi.", show_alert=True)


# ---------------------------------------------------------------- my posts


@router.callback_query(F.data == "job:mine")
async def cb_mine(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    posts = await js.my_posts(session, user)
    if not posts:
        await _reply(callback, "Sizda hali e'lon yo'q.", menu_kb())
        return
    lines = ["🗂 <b>Mening e'lonlarim</b>", ""]
    for post in posts:
        lines.append(
            f"№{post.id} · {js.KIND_LABELS[post.kind]} · {html.escape(post.title)} — "
            f"{js.STATUS_LABELS.get(post.status, post.status)}"
        )
        if post.status == POST_REJECTED and post.reject_reason:
            lines.append(f"   Sabab: {html.escape(post.reject_reason)}")
    rows = [
        [_btn(f"🔒 №{post.id} ni yopish", f"job:close:{post.id}")]
        for post in posts
        if post.status in (POST_PENDING, POST_ACTIVE)
    ]
    rows.append([_btn("🏠 Jobish menyusi", "job:home")])
    await _reply(callback, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.regexp(r"^job:close:\d+$"))
async def cb_close(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    if await js.close_post(session, user, _index(callback.data)):
        await callback.answer("E'lon yopildi", show_alert=True)
    else:
        await callback.answer("E'lon topilmadi yoki allaqachon yopilgan.", show_alert=True)

"""Ustoz section (F12.7): teacher profile + moderation, groups, attendance, homework, fees; student side.

Teacher: /ustoz. Student: /ustozlar, /guruh <KOD>. Callback prefix ``tch:``.
"""

import html
import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.public.lawyer_request import is_staff, staff_chat_ids
from app.bot.i18n import t
from app.bot.keyboards.keyboards import phone_request_kb
from app.db.models.group_chat import LINK_TEACHER
from app.db.models.teacher import PROFILE_ACTIVE, TeacherGroup, TeacherProfile
from app.db.models.user import User
from app.services import teacher_service as ts
from app.services.finance_service import parse_amount
from app.services.group_service import linked_chat_ids
from app.services.job_service import REGIONS
from app.services.push_service import today_tashkent

logger = logging.getLogger(__name__)

router = Router(name="teacher_router")
router.message.filter(F.chat.type == "private")

TEACHER_INTRO = (
    "👨‍🏫 <b>Ustoz</b>\n\n"
    "Guruhlar, davomat, uy vazifalari va oylik to'lovlar bir joyda. O'z sahifangizni to'ldirasiz: "
    "o'quvchilar sizni «Ustozlar» ro'yxatida ko'radi va kursingizga so'rov yuboradi.\n\n"
    "Sahifangiz moderatsiyadan o'tgach ko'rinadi."
)
STUDENT_INTRO = (
    "🎓 <b>Ustozlar</b>\n\n"
    "Fan bo'yicha ustoz toping va kursiga so'rov yuboring. Ustoz bergan kod bilan guruhga qo'shiling: "
    "<code>/guruh KOD</code>"
)
REJECT_REASONS: dict[str, str] = {
    "incomplete": "Ma'lumot to'liq emas",
    "fake": "Ma'lumot ishonchsiz",
    "rules": "Qoidalarga zid",
}


class TeacherStates(StatesGroup):
    name = State()
    subject = State()
    region = State()
    experience = State()
    bio = State()
    price = State()
    group_name = State()
    group_schedule = State()
    group_fee = State()
    homework = State()
    request_message = State()


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _kb(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=list(rows))


def _options_kb(options: tuple[str, ...], prefix: str, with_all: bool = False) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [[_btn("🌐 Barchasi", f"{prefix}:a")]] if with_all else []
    for i in range(0, len(options), 2):
        rows.append([_btn(label, f"{prefix}:{i + j}") for j, label in enumerate(options[i : i + 2])])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _ints(data: str | None) -> list[int]:
    return [int(part) for part in (data or "").split(":") if part.isdigit()]


def _clean(text: str | None, limit: int) -> str:
    return " ".join((text or "").split())[:limit]


async def _reply(callback: CallbackQuery, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
    if isinstance(callback.message, Message):
        await callback.message.answer(text, reply_markup=markup)
    await callback.answer()


async def _safe_send(bot: Bot, chat_id: int, text: str, markup: InlineKeyboardMarkup | None = None) -> bool:
    try:
        await bot.send_message(chat_id, text, reply_markup=markup)
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("Ustoz: could not send to %s: %s", chat_id, e)
        return False


async def _ask_phone(target: Message, user: User) -> None:
    lang = "ru" if user.language == "ru" else "uz"
    await target.answer(t("phone_required", lang), reply_markup=phone_request_kb(lang))


def panel_kb(pending: int) -> InlineKeyboardMarkup:
    requests = f"📨 So'rovlar ({pending})" if pending else "📨 So'rovlar"
    return _kb(
        [_btn("👥 Guruhlarim", "tch:groups"), _btn("➕ Yangi guruh", "tch:newg")],
        [_btn(requests, "tch:reqs"), _btn("✏️ Profilni tahrirlash", "tch:reg")],
    )


def group_kb(group_id: int) -> InlineKeyboardMarkup:
    return _kb(
        [_btn("✅ Davomat (bugun)", f"tch:att:{group_id}"), _btn("📚 Uy vazifasi", f"tch:hw:{group_id}")],
        [_btn("💳 To'lovlar (shu oy)", f"tch:fee:{group_id}"), _btn("📊 Hisobot", f"tch:rep:{group_id}")],
    )


async def _active_teacher(session: AsyncSession, user: User | None) -> TeacherProfile | None:
    if user is None:
        return None
    profile = await ts.get_profile(session, user.id)
    return profile if profile is not None and profile.status == PROFILE_ACTIVE else None


# ================================================================ teacher: profile


@router.message(Command("ustoz"))
async def handle_teacher_panel(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    if user is None:
        return
    await state.clear()
    profile = await ts.get_profile(session, user.id)
    if profile is None:
        await message.answer(TEACHER_INTRO, reply_markup=_kb([_btn("📝 Ro'yxatdan o'tish", "tch:reg")]))
        return
    if profile.status != PROFILE_ACTIVE:
        await message.answer(
            ts.format_profile(profile, with_status=True), reply_markup=_kb([_btn("✏️ Tahrirlash", "tch:reg")])
        )
        return
    pending = len(await ts.pending_requests(session, profile.id))
    students = await ts.student_count(session, profile.id)
    await message.answer(ts.format_profile(profile, students, with_status=True), reply_markup=panel_kb(pending))


@router.callback_query(F.data == "tch:reg")
async def cb_register(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    if not user.phone_number:
        if isinstance(callback.message, Message):
            await _ask_phone(callback.message, user)
        await callback.answer()
        return
    await state.clear()
    await state.set_state(TeacherStates.name)
    await _reply(callback, "1/6. Ism-familiyangizni yozing (o'quvchilar shu nomni ko'radi):")


@router.message(TeacherStates.name, F.text)
async def handle_name(message: Message, state: FSMContext) -> None:
    name = _clean(message.text, 120)
    if len(name) < 3:
        await message.answer("Ism-familiyani to'liq yozing.")
        return
    await state.update_data(full_name=name)
    await state.set_state(TeacherStates.subject)
    await message.answer("2/6. Qaysi fandan dars berasiz?", reply_markup=_options_kb(ts.SUBJECTS, "tch:s"))


@router.callback_query(TeacherStates.subject, F.data.regexp(r"^tch:s:\d+$"))
async def cb_subject(callback: CallbackQuery, state: FSMContext) -> None:
    idx = _ints(callback.data)[0]
    if idx >= len(ts.SUBJECTS):
        await callback.answer()
        return
    await state.update_data(subject=ts.SUBJECTS[idx])
    await state.set_state(TeacherStates.region)
    await _reply(callback, f"Fan: {ts.SUBJECTS[idx]}\n\n3/6. Qayerda dars berasiz?", _options_kb(REGIONS, "tch:r"))


@router.callback_query(TeacherStates.region, F.data.regexp(r"^tch:r:\d+$"))
async def cb_region(callback: CallbackQuery, state: FSMContext) -> None:
    idx = _ints(callback.data)[0]
    if idx >= len(REGIONS):
        await callback.answer()
        return
    await state.update_data(region=REGIONS[idx])
    await state.set_state(TeacherStates.experience)
    await _reply(callback, f"Hudud: {REGIONS[idx]}\n\n4/6. Tajribangiz (masalan: «8 yil, 2 000 o'quvchi tayyorlaganman»):")


@router.message(TeacherStates.experience, F.text)
async def handle_experience(message: Message, state: FSMContext) -> None:
    experience = _clean(message.text, 120)
    if len(experience) < 2:
        await message.answer("Tajribangizni qisqacha yozing.")
        return
    await state.update_data(experience=experience)
    await state.set_state(TeacherStates.bio)
    await message.answer("5/6. O'zingiz va kursingiz haqida yozing: dastur, natijalar, dars formati (kamida 20 belgi).")


@router.message(TeacherStates.bio, F.text)
async def handle_bio(message: Message, state: FSMContext) -> None:
    bio = (message.text or "").strip()[:1500]
    if len(bio) < 20:
        await message.answer("Biroz batafsilroq yozing (kamida 20 belgi).")
        return
    await state.update_data(bio=bio)
    await state.set_state(TeacherStates.price)
    await message.answer("6/6. Kurs narxi (masalan: «oyiga 400 ming so'm», «kelishiladi»):")


@router.message(TeacherStates.price, F.text)
async def handle_price(
    message: Message, state: FSMContext, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    price = _clean(message.text, 60)
    if user is None or not price:
        return
    data = await state.get_data()
    await state.clear()
    try:
        draft = ts.ProfileDraft(
            full_name=data["full_name"],
            subject=data["subject"],
            region=data["region"],
            experience=data["experience"],
            bio=data["bio"],
            price=price,
        )
    except KeyError:
        await message.answer("Ma'lumotlar topilmadi, /ustoz orqali qaytadan boshlang.")
        return
    profile = await ts.save_profile(session, user, draft)
    await send_profile_to_moderation(bot, session, profile, user)
    await message.answer("✅ Sahifangiz moderatsiyaga yuborildi. Tasdiqlangach, xabar beraman.")


async def send_profile_to_moderation(bot: Bot, session: AsyncSession, profile: TeacherProfile, user: User) -> int:
    phone = html.escape(user.phone_number or "—")
    text = f"🛂 <b>Ustoz sahifasi №{profile.id}</b>\nMuallif: {ts.user_link(user)}, tel: {phone}\n\n{ts.format_profile(profile)}"
    kb = _kb([_btn("✅ Tasdiqlash", f"tch:mod:ok:{profile.id}"), _btn("❌ Rad etish", f"tch:mod:no:{profile.id}")])
    delivered = 0
    for chat_id in await staff_chat_ids(session):
        delivered += await _safe_send(bot, chat_id, text, kb)
    return delivered


@router.callback_query(F.data.regexp(r"^tch:mod:(ok|no):\d+$"))
async def cb_moderate(callback: CallbackQuery, session: AsyncSession, bot: Bot) -> None:
    if not callback.from_user or not await is_staff(session, callback.from_user.id):
        await callback.answer("Faqat moderator uchun.", show_alert=True)
        return
    profile_id = _ints(callback.data)[0]
    if (callback.data or "").startswith("tch:mod:no:"):
        rows = [[_btn(label, f"tch:rej:{profile_id}:{code}")] for code, label in REJECT_REASONS.items()]
        if isinstance(callback.message, Message):
            await callback.message.edit_reply_markup(reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        await callback.answer("Sababni tanlang")
        return
    profile = await ts.moderate_profile(session, profile_id, True)
    await _finish_moderation(callback, bot, session, profile, "✅ Tasdiqlandi")


@router.callback_query(F.data.regexp(r"^tch:rej:\d+:[a-z]+$"))
async def cb_reject(callback: CallbackQuery, session: AsyncSession, bot: Bot) -> None:
    if not callback.from_user or not await is_staff(session, callback.from_user.id):
        await callback.answer("Faqat moderator uchun.", show_alert=True)
        return
    code = (callback.data or "").rsplit(":", 1)[1]
    if code not in REJECT_REASONS:
        await callback.answer()
        return
    profile = await ts.moderate_profile(session, _ints(callback.data)[0], False, REJECT_REASONS[code])
    await _finish_moderation(callback, bot, session, profile, f"❌ Rad etildi: {REJECT_REASONS[code]}")


async def _finish_moderation(
    callback: CallbackQuery, bot: Bot, session: AsyncSession, profile: TeacherProfile | None, label: str
) -> None:
    if profile is None:
        await callback.answer("Allaqachon ko'rib chiqilgan.", show_alert=True)
        return
    who = html.escape(callback.from_user.full_name if callback.from_user else "")
    if isinstance(callback.message, Message) and callback.message.text is not None:
        try:
            await callback.message.edit_text(f"{callback.message.html_text}\n\n<b>Holat:</b> {label} — {who}")
        except Exception as e:  # noqa: BLE001
            logger.debug("Could not update teacher moderation card: %s", e)
    await callback.answer(label)
    owner = await session.get(User, profile.user_id)
    if owner is None or owner.platform != "telegram":
        return
    if profile.status == PROFILE_ACTIVE:
        text = "✅ Ustoz sahifangiz tasdiqlandi va «Ustozlar» ro'yxatida ko'rinadi. Boshqaruv: /ustoz"
    else:
        text = f"❌ Ustoz sahifangiz rad etildi.\nSabab: {html.escape(profile.reject_reason or '—')}\nTahrirlash: /ustoz"
    await _safe_send(bot, owner.telegram_id, text)


# ================================================================ teacher: groups


@router.callback_query(F.data == "tch:groups")
async def cb_groups(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    teacher = await _active_teacher(session, user)
    if teacher is None:
        await callback.answer("Avval ustoz sahifangiz tasdiqlanishi kerak.", show_alert=True)
        return
    groups = await ts.teacher_groups(session, teacher.id)
    if not groups:
        await _reply(callback, "Hali guruh yo'q.", _kb([_btn("➕ Yangi guruh", "tch:newg")]))
        return
    rows = [[_btn(f"👥 {group.name}", f"tch:g:{group.id}")] for group in groups]
    await _reply(callback, "Guruhni tanlang:", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.regexp(r"^tch:g:\d+$"))
async def cb_group(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    group = await ts.own_group(session, user, _ints(callback.data)[0]) if user else None
    if group is None:
        await callback.answer("Guruh topilmadi.", show_alert=True)
        return
    members = await ts.group_members(session, group.id)
    await _reply(callback, ts.format_group(group, len(members)), group_kb(group.id))


@router.callback_query(F.data == "tch:newg")
async def cb_new_group(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    if await _active_teacher(session, user) is None:
        await callback.answer("Avval ustoz sahifangiz tasdiqlanishi kerak.", show_alert=True)
        return
    await state.set_state(TeacherStates.group_name)
    await _reply(callback, "Guruh nomi (masalan: «Matematika — 11-sinf, kechki»):")


@router.message(TeacherStates.group_name, F.text)
async def handle_group_name(message: Message, state: FSMContext) -> None:
    name = _clean(message.text, 80)
    if len(name) < 2:
        await message.answer("Guruh nomini yozing.")
        return
    await state.update_data(group_name=name)
    await state.set_state(TeacherStates.group_schedule)
    await message.answer("Dars jadvali (masalan: «Du, Cho, Ju — 15:00»):")


@router.message(TeacherStates.group_schedule, F.text)
async def handle_group_schedule(message: Message, state: FSMContext) -> None:
    schedule = _clean(message.text, 120)
    if not schedule:
        return
    await state.update_data(group_schedule=schedule)
    await state.set_state(TeacherStates.group_fee)
    await message.answer("Oylik to'lov (masalan: «400 ming»). Bepul bo'lsa — «0»:")


def parse_fee(text: str) -> int | None:
    cleaned = text.strip().lower()
    if cleaned in ("0", "bepul", "yo'q", "бесплатно"):
        return 0
    parsed = parse_amount(cleaned)
    return parsed[0] if parsed else None


@router.message(TeacherStates.group_fee, F.text)
async def handle_group_fee(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    fee = parse_fee(message.text or "")
    if fee is None:
        await message.answer("Summani tushunmadim. Masalan: «400 ming» yoki «0».")
        return
    data = await state.get_data()
    await state.clear()
    teacher = await _active_teacher(session, user)
    if teacher is None:
        return
    group = await ts.create_group(session, teacher, data.get("group_name", "Guruh"), data.get("group_schedule", "—"), fee)
    if group is None:
        await message.answer(f"Guruh yaratilmadi: ko'pi bilan {ts.MAX_GROUPS} ta faol guruh bo'lishi mumkin.")
        return
    await message.answer(
        f"✅ Guruh yaratildi.\n\n{ts.format_group(group, 0)}\n\nKodni o'quvchilarga yuboring.",
        reply_markup=group_kb(group.id),
    )


# ---------------------------------------------------------------- attendance


def attendance_kb(group_id: int, members: list[User], absent: set[int]) -> InlineKeyboardMarkup:
    rows = [
        [_btn(f"{'❌' if m.id in absent else '✅'} {m.full_name or m.id}", f"tch:at:{group_id}:{m.id}")]
        for m in members
    ]
    rows.append([_btn("💾 Saqlash", f"tch:ats:{group_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.callback_query(F.data.regexp(r"^tch:att:\d+$"))
async def cb_attendance(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    group = await ts.own_group(session, user, _ints(callback.data)[0]) if user else None
    if group is None:
        await callback.answer("Guruh topilmadi.", show_alert=True)
        return
    members = await ts.group_members(session, group.id)
    if not members:
        await callback.answer("Guruhda hali o'quvchi yo'q.", show_alert=True)
        return
    await state.update_data(att_group=group.id, att_absent=[])
    await _reply(
        callback,
        f"✅ Davomat · {html.escape(group.name)} · {today_tashkent():%d.%m.%Y}\nKelmaganlarni belgilang:",
        attendance_kb(group.id, members, set()),
    )


@router.callback_query(F.data.regexp(r"^tch:at:\d+:\d+$"))
async def cb_attendance_toggle(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    group_id, student_id = _ints(callback.data)
    group = await ts.own_group(session, user, group_id) if user else None
    data = await state.get_data()
    if group is None or data.get("att_group") != group_id:
        await callback.answer("Davomatni qaytadan oching.", show_alert=True)
        return
    absent = set(data.get("att_absent", []))
    absent ^= {student_id}
    await state.update_data(att_absent=sorted(absent))
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(
            reply_markup=attendance_kb(group_id, await ts.group_members(session, group_id), absent)
        )
    await callback.answer()


@router.callback_query(F.data.regexp(r"^tch:ats:\d+$"))
async def cb_attendance_save(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    group_id = _ints(callback.data)[0]
    group = await ts.own_group(session, user, group_id) if user else None
    data = await state.get_data()
    if group is None or data.get("att_group") != group_id:
        await callback.answer("Davomatni qaytadan oching.", show_alert=True)
        return
    absent = set(data.get("att_absent", []))
    await state.update_data(att_group=None, att_absent=[])
    present, missing = await ts.save_attendance(session, group, today_tashkent(), absent)
    for member in await ts.group_members(session, group_id):
        if member.id in absent:
            await _safe_send(
                bot, member.telegram_id, f"📋 Bugun «{html.escape(group.name)}» darsiga kelmadingiz deb belgilandi."
            )
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            f"💾 Davomat saqlandi · {html.escape(group.name)}: keldi {present}, kelmadi {missing}."
        )
    await callback.answer()


# ---------------------------------------------------------------- homework


@router.callback_query(F.data.regexp(r"^tch:hw:\d+$"))
async def cb_homework(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    group = await ts.own_group(session, user, _ints(callback.data)[0]) if user else None
    if group is None:
        await callback.answer("Guruh topilmadi.", show_alert=True)
        return
    await state.set_state(TeacherStates.homework)
    await state.update_data(hw_group=group.id)
    await _reply(callback, f"📚 «{html.escape(group.name)}» uchun uy vazifasini yozing. U har bir o'quvchiga yuboriladi.")


@router.message(TeacherStates.homework, F.text)
async def handle_homework(
    message: Message, state: FSMContext, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    data = await state.get_data()
    await state.clear()
    group = await ts.own_group(session, user, int(data.get("hw_group") or 0)) if user else None
    text = (message.text or "").strip()[:3000]
    if group is None or not text:
        await message.answer("Guruh topilmadi.")
        return
    await ts.add_homework(session, group, text)
    post = f"📚 <b>Uy vazifasi · {html.escape(group.name)}</b>\n\n{html.escape(text)}"
    sent = 0
    for member in await ts.group_members(session, group.id):
        sent += await _safe_send(bot, member.telegram_id, post)
    chats = 0
    for chat_id in await linked_chat_ids(session, LINK_TEACHER, group.id):
        chats += await _safe_send(bot, chat_id, post)
    where = f" va {chats} ta bog'langan Telegram guruhiga" if chats else ""
    await message.answer(f"✅ Uy vazifasi {sent} ta o'quvchiga{where} yuborildi.", reply_markup=group_kb(group.id))


# ---------------------------------------------------------------- fees and report


async def _fee_kb(session: AsyncSession, group: TeacherGroup) -> InlineKeyboardMarkup:
    stats = await ts.member_stats(session, group, ts.month_key(today_tashkent()))
    rows = [
        [_btn(f"{'✅' if s.paid else '⬜️'} {s.user.full_name or s.user.id}", f"tch:ft:{group.id}:{s.user.id}")]
        for s in stats
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.callback_query(F.data.regexp(r"^tch:fee:\d+$"))
async def cb_fees(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    group = await ts.own_group(session, user, _ints(callback.data)[0]) if user else None
    if group is None:
        await callback.answer("Guruh topilmadi.", show_alert=True)
        return
    if not await ts.group_members(session, group.id):
        await callback.answer("Guruhda hali o'quvchi yo'q.", show_alert=True)
        return
    month = ts.month_key(today_tashkent())
    await _reply(
        callback,
        f"💳 To'lovlar · {html.escape(group.name)} · {month}\nTo'laganlarni belgilang (faqat qayd, pul o'tkazilmaydi):",
        await _fee_kb(session, group),
    )


@router.callback_query(F.data.regexp(r"^tch:ft:\d+:\d+$"))
async def cb_fee_toggle(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    group_id, student_id = _ints(callback.data)
    group = await ts.own_group(session, user, group_id) if user else None
    if group is None:
        await callback.answer("Guruh topilmadi.", show_alert=True)
        return
    paid = await ts.toggle_fee(session, group, student_id, ts.month_key(today_tashkent()))
    if paid is None:
        await callback.answer("O'quvchi guruhda emas.", show_alert=True)
        return
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=await _fee_kb(session, group))
    await callback.answer("To'landi" if paid else "To'lanmagan")


@router.callback_query(F.data.regexp(r"^tch:rep:\d+$"))
async def cb_report(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    group = await ts.own_group(session, user, _ints(callback.data)[0]) if user else None
    if group is None:
        await callback.answer("Guruh topilmadi.", show_alert=True)
        return
    month = ts.month_key(today_tashkent())
    stats = await ts.member_stats(session, group, month)
    lines = [f"📊 <b>{html.escape(group.name)}</b> · {month}", ""]
    if not stats:
        lines.append("Guruhda hali o'quvchi yo'q.")
    for s in stats:
        paid = "✅ to'langan" if s.paid else "❌ to'lanmagan"
        lines.append(f"• {html.escape(s.user.full_name or str(s.user.id))}: davomat {s.present}/{s.lessons}, {paid}")
    unpaid = sum(1 for s in stats if not s.paid)
    if stats and group.monthly_fee:
        lines += ["", f"Kutilayotgan to'lov: {ts.money(unpaid * group.monthly_fee)} ({unpaid} o'quvchi)"]
    await _reply(callback, "\n".join(lines), group_kb(group.id))


# ---------------------------------------------------------------- course requests (teacher side)


@router.callback_query(F.data == "tch:reqs")
async def cb_requests(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    teacher = await _active_teacher(session, user)
    if teacher is None:
        await callback.answer()
        return
    pending = await ts.pending_requests(session, teacher.id)
    if not pending:
        await _reply(callback, "Yangi so'rovlar yo'q.")
        return
    for request, student in pending:
        await _reply(
            callback,
            f"📨 {ts.user_link(student)}:\n{html.escape(request.message)}",
            _kb([_btn("✅ Qabul qilaman", f"tch:ra:{request.id}"), _btn("❌ Rad etaman", f"tch:rd:{request.id}")]),
        )


@router.callback_query(F.data.regexp(r"^tch:r[ad]:\d+$"))
async def cb_request_answer(
    callback: CallbackQuery, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    if user is None:
        await callback.answer()
        return
    accept = (callback.data or "").startswith("tch:ra:")
    request = await ts.answer_request(session, user, _ints(callback.data)[0], accept)
    if request is None:
        await callback.answer("So'rov topilmadi yoki javob berilgan.", show_alert=True)
        return
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception as e:  # noqa: BLE001
            logger.debug("Could not clear request buttons: %s", e)
    student = await session.get(User, request.student_user_id)
    teacher = await ts.get_profile(session, user.id)
    if student is None or teacher is None:
        await callback.answer()
        return
    if accept:
        await _safe_send(
            bot,
            student.telegram_id,
            f"✅ Ustoz {html.escape(teacher.full_name)} so'rovingizni qabul qildi. "
            f"Ustoz bilan bog'laning: {ts.user_link(user)}\nGuruh kodini olgach: <code>/guruh KOD</code>",
        )
        await _reply(callback, f"✅ Qabul qilindi. O'quvchi: {ts.user_link(student)}. Unga guruh kodini yuboring.")
    else:
        await _safe_send(bot, student.telegram_id, f"Ustoz {html.escape(teacher.full_name)} hozircha qabul qila olmaydi.")
        await callback.answer("Rad etildi")


# ================================================================ student side


def student_kb() -> InlineKeyboardMarkup:
    return _kb([_btn("🔎 Ustoz topish", "tch:find"), _btn("📚 Mening guruhlarim", "tch:my")])


@router.message(Command("ustozlar"))
async def handle_student_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(STUDENT_INTRO, reply_markup=student_kb())


@router.callback_query(F.data == "tch:find")
async def cb_find(callback: CallbackQuery) -> None:
    await _reply(callback, "📘 Qaysi fan bo'yicha?", _options_kb(ts.SUBJECTS, "tch:tp", with_all=True))


@router.callback_query(F.data.regexp(r"^tch:tp:(a|\d+)(:\d+)?$"))
async def cb_teacher_page(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    parts = (callback.data or "").split(":")
    raw_subject = parts[2]
    offset = int(parts[3]) if len(parts) > 3 else 0
    subject = None if raw_subject == "a" else ts.SUBJECTS[min(int(raw_subject), len(ts.SUBJECTS) - 1)]
    profile, total = await ts.list_teachers(session, subject, user.id, offset)
    if profile is None:
        await _reply(callback, "Bu fan bo'yicha hozircha ustoz yo'q.", student_kb())
        return
    nav: list[InlineKeyboardButton] = []
    if offset > 0:
        nav.append(_btn("⬅️", f"tch:tp:{raw_subject}:{offset - 1}"))
    if offset + 1 < total:
        nav.append(_btn("➡️ Keyingi", f"tch:tp:{raw_subject}:{offset + 1}"))
    rows = [[_btn("📨 Kursga so'rov yuborish", f"tch:req:{profile.id}")]]
    if nav:
        rows.append(nav)
    students = await ts.student_count(session, profile.id)
    text = f"{offset + 1}/{total}\n\n{ts.format_profile(profile, students)}"
    markup = InlineKeyboardMarkup(inline_keyboard=rows)
    if len(parts) > 3 and isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(text, reply_markup=markup)
            await callback.answer()
            return
        except Exception as e:  # noqa: BLE001
            logger.debug("Could not edit teacher page: %s", e)
    await _reply(callback, text, markup)


@router.callback_query(F.data.regexp(r"^tch:req:\d+$"))
async def cb_request(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    if not user.phone_number:
        if isinstance(callback.message, Message):
            await _ask_phone(callback.message, user)
        await callback.answer()
        return
    await state.set_state(TeacherStates.request_message)
    await state.update_data(req_teacher=_ints(callback.data)[0])
    await _reply(callback, "Ustozga qisqa xabar yozing: sinfingiz, maqsadingiz, qulay vaqt.")


@router.message(TeacherStates.request_message, F.text)
async def handle_request_message(
    message: Message, state: FSMContext, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    data = await state.get_data()
    await state.clear()
    if user is None:
        return
    code, request = await ts.request_course(session, user, int(data.get("req_teacher") or 0), (message.text or "")[:500])
    if code == "own":
        await message.answer("Bu sizning sahifangiz.")
        return
    if code == "exists":
        await message.answer("Bu ustozga so'rov allaqachon yuborilgan.")
        return
    if code != "ok" or request is None:
        await message.answer("Ustoz topilmadi.")
        return
    teacher = await session.get(TeacherProfile, request.teacher_id)
    owner = await session.get(User, teacher.user_id) if teacher else None
    if owner is not None:
        await _safe_send(
            bot,
            owner.telegram_id,
            f"📨 <b>Kursga yangi so'rov</b>\n{ts.user_link(user)}:\n{html.escape(request.message)}",
            _kb([_btn("✅ Qabul qilaman", f"tch:ra:{request.id}"), _btn("❌ Rad etaman", f"tch:rd:{request.id}")]),
        )
    await message.answer("✅ So'rov ustozga yuborildi. Javobni shu yerga yozaman.", reply_markup=student_kb())


@router.message(Command("guruh"))
async def handle_join(
    message: Message, command: CommandObject, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    if user is None:
        return
    if not command.args:
        await message.answer("Ustoz bergan kodni yozing: <code>/guruh KOD</code>")
        return
    code, group = await ts.join_group(session, user, command.args)
    texts = {
        "not_found": "Bunday kodli guruh topilmadi.",
        "own": "Bu o'zingizning guruhingiz.",
        "already": "Siz allaqachon shu guruhdasiz.",
        "full": "Guruh to'lgan.",
    }
    if code != "ok" or group is None:
        await message.answer(texts.get(code, "Guruh topilmadi."))
        return
    await message.answer(f"✅ Siz «{html.escape(group.name)}» guruhiga qo'shildingiz.\n🗓 {html.escape(group.schedule)}")
    teacher = await session.get(TeacherProfile, group.teacher_id)
    owner = await session.get(User, teacher.user_id) if teacher else None
    if owner is not None:
        await _safe_send(bot, owner.telegram_id, f"🙋 {ts.user_link(user)} «{html.escape(group.name)}» guruhiga qo'shildi.")


@router.callback_query(F.data == "tch:my")
async def cb_my_groups(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    groups = await ts.student_groups(session, user)
    if not groups:
        await _reply(callback, "Siz hali hech qaysi guruhda emassiz. Ustoz bergan kod bilan: <code>/guruh KOD</code>")
        return
    month = ts.month_key(today_tashkent())
    lines = ["📚 <b>Mening guruhlarim</b>"]
    rows: list[list[InlineKeyboardButton]] = []
    for group, teacher in groups:
        mine = next((s for s in await ts.member_stats(session, group, month) if s.user.id == user.id), None)
        lines += ["", f"👥 <b>{html.escape(group.name)}</b> — {html.escape(teacher.full_name)}", f"🗓 {html.escape(group.schedule)}"]
        if mine is not None:
            paid = "to'langan ✅" if mine.paid else ("to'lanmagan" if group.monthly_fee else "bepul")
            lines.append(f"📋 Shu oy davomat: {mine.present}/{mine.lessons} · To'lov: {paid}")
        homework = await ts.latest_homework(session, group.id)
        if homework is not None:
            lines.append(f"📚 Oxirgi vazifa: {html.escape(homework.text[:300])}")
        rows.append([_btn(f"🚪 «{group.name}» dan chiqish", f"tch:leave:{group.id}")])
    await _reply(callback, "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.regexp(r"^tch:leave:\d+$"))
async def cb_leave(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    left = await ts.leave_group(session, user, _ints(callback.data)[0])
    await callback.answer("Guruhdan chiqdingiz" if left else "Siz bu guruhda emassiz", show_alert=True)


"""Universitet section (F12.8): coordinator panel, student groups, timetable, lesson attendance.

Coordinator: /universitet. Student: /talaba <KOD>, /jadval. Callback prefix ``uni:``.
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
from app.db.models.university import UNI_ACTIVE, UniGroup, University
from app.db.models.user import User
from app.services import university_service as us
from app.services.push_service import today_tashkent

logger = logging.getLogger(__name__)

router = Router(name="university_router")
router.message.filter(F.chat.type == "private")

INTRO = (
    "🏛 <b>Universitet</b>\n\n"
    "Universitetingizni platformaga ulang: guruhlar, dars jadvali va davomat Telegram ichida. "
    "Talabalar koordinator bergan kod bilan o'z guruhiga qo'shiladi va jadvalni /jadval orqali ko'radi.\n\n"
    "Ulanish so'rovi moderatsiyadan o'tadi."
)
SCHEDULE_HELP = (
    "🗓 Haftalik jadvalni har bir darsni alohida qatorda yuboring:\n"
    "<code>Du 08:30 Fuqarolik huquqi, 204-xona\n"
    "Du 10:00 Konstitutsiyaviy huquq\n"
    "Cho 13:30 Jinoyat huquqi, 3-bino 110</code>\n\n"
    "Kunlar: Du, Se, Cho, Pa, Ju, Sh, Ya. Xona vergul bilan ixtiyoriy. Yangi jadval eskisining o'rnini egallaydi."
)
REJECT_REASONS: dict[str, str] = {
    "unverified": "Koordinator tasdiqlanmadi",
    "incomplete": "Ma'lumot to'liq emas",
    "dup": "Universitet allaqachon ulangan",
}


class UniStates(StatesGroup):
    name = State()
    city = State()
    position = State()
    group_name = State()
    schedule = State()
    student_name = State()


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _kb(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=list(rows))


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
        logger.warning("Universitet: could not send to %s: %s", chat_id, e)
        return False


def panel_kb() -> InlineKeyboardMarkup:
    return _kb([_btn("👥 Guruhlar", "uni:groups"), _btn("➕ Yangi guruh", "uni:newg")])


def group_kb(group_id: int) -> InlineKeyboardMarkup:
    return _kb(
        [_btn("🗓 Jadvalni kiritish", f"uni:sch:{group_id}"), _btn("✅ Davomat (bugun)", f"uni:att:{group_id}")],
        [_btn("📊 Oylik davomat", f"uni:rep:{group_id}")],
    )


async def _active_university(session: AsyncSession, user: User | None) -> University | None:
    if user is None:
        return None
    university = await us.get_by_coordinator(session, user.id)
    return university if university is not None and university.status == UNI_ACTIVE else None


async def _group_card(session: AsyncSession, group: UniGroup) -> str:
    students = await us.group_students(session, group.id)
    lessons = await us.lessons_of(session, group.id)
    return (
        f"👥 <b>{html.escape(group.name)}</b>\n"
        f"🎓 Talabalar: {len(students)}\n"
        f"🔑 Qo'shilish: <code>/talaba {group.invite_code}</code>\n\n"
        f"{us.format_lessons(lessons)}"
    )


# ================================================================ coordinator


@router.message(Command("universitet"))
async def handle_panel(message: Message, state: FSMContext, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        return
    await state.clear()
    university = await us.get_by_coordinator(session, user.id)
    if university is None:
        await message.answer(INTRO, reply_markup=_kb([_btn("📝 Universitetni ulash", "uni:apply")]))
        return
    if university.status != UNI_ACTIVE:
        await message.answer(us.format_university(university), reply_markup=_kb([_btn("✏️ Tahrirlash", "uni:apply")]))
        return
    groups = await us.groups_of(session, university.id)
    await message.answer(f"{us.format_university(university)}\nGuruhlar: {len(groups)}", reply_markup=panel_kb())


@router.callback_query(F.data == "uni:apply")
async def cb_apply(callback: CallbackQuery, state: FSMContext, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    if not user.phone_number:
        lang = "ru" if user.language == "ru" else "uz"
        if isinstance(callback.message, Message):
            await callback.message.answer(t("phone_required", lang), reply_markup=phone_request_kb(lang))
        await callback.answer()
        return
    await state.clear()
    await state.set_state(UniStates.name)
    await _reply(callback, "1/3. Universitetning to'liq nomi:")


@router.message(UniStates.name, F.text)
async def handle_name(message: Message, state: FSMContext) -> None:
    name = _clean(message.text, 150)
    if len(name) < 3:
        await message.answer("Nomni to'liq yozing.")
        return
    await state.update_data(uni_name=name)
    await state.set_state(UniStates.city)
    await message.answer("2/3. Shahar:")


@router.message(UniStates.city, F.text)
async def handle_city(message: Message, state: FSMContext) -> None:
    city = _clean(message.text, 60)
    if len(city) < 2:
        await message.answer("Shaharni yozing.")
        return
    await state.update_data(uni_city=city)
    await state.set_state(UniStates.position)
    await message.answer("3/3. Universitetdagi lavozimingiz (masalan: «O'quv bo'limi boshlig'i»):")


@router.message(UniStates.position, F.text)
async def handle_position(
    message: Message, state: FSMContext, session: AsyncSession, bot: Bot, user: User | None = None
) -> None:
    position = _clean(message.text, 120)
    if user is None or len(position) < 2:
        await message.answer("Lavozimingizni yozing.")
        return
    data = await state.get_data()
    await state.clear()
    if "uni_name" not in data or "uni_city" not in data:
        await message.answer("Ma'lumotlar topilmadi, /universitet orqali qaytadan boshlang.")
        return
    university = await us.apply(session, user, str(data["uni_name"]), str(data["uni_city"]), position)
    await send_to_moderation(bot, session, university, user)
    await message.answer("✅ So'rov moderatsiyaga yuborildi. Tasdiqlangach, xabar beraman.")


async def send_to_moderation(bot: Bot, session: AsyncSession, university: University, user: User) -> int:
    name = html.escape(user.full_name or "Foydalanuvchi")
    phone = html.escape(user.phone_number or "—")
    text = (
        f"🛂 <b>Universitet ulash so'rovi №{university.id}</b>\n"
        f'Koordinator: <a href="tg://user?id={user.telegram_id}">{name}</a>, tel: {phone}\n\n'
        f"{us.format_university(university)}"
    )
    kb = _kb([_btn("✅ Tasdiqlash", f"uni:mod:ok:{university.id}"), _btn("❌ Rad etish", f"uni:mod:no:{university.id}")])
    delivered = 0
    for chat_id in await staff_chat_ids(session):
        delivered += await _safe_send(bot, chat_id, text, kb)
    return delivered


@router.callback_query(F.data.regexp(r"^uni:mod:(ok|no):\d+$"))
async def cb_moderate(callback: CallbackQuery, session: AsyncSession, bot: Bot) -> None:
    if not callback.from_user or not await is_staff(session, callback.from_user.id):
        await callback.answer("Faqat moderator uchun.", show_alert=True)
        return
    university_id = _ints(callback.data)[0]
    if (callback.data or "").startswith("uni:mod:no:"):
        rows = [[_btn(label, f"uni:rej:{university_id}:{code}")] for code, label in REJECT_REASONS.items()]
        if isinstance(callback.message, Message):
            await callback.message.edit_reply_markup(reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        await callback.answer("Sababni tanlang")
        return
    await _finish_moderation(callback, bot, session, await us.moderate(session, university_id, True), "✅ Tasdiqlandi")


@router.callback_query(F.data.regexp(r"^uni:rej:\d+:[a-z]+$"))
async def cb_reject(callback: CallbackQuery, session: AsyncSession, bot: Bot) -> None:
    if not callback.from_user or not await is_staff(session, callback.from_user.id):
        await callback.answer("Faqat moderator uchun.", show_alert=True)
        return
    code = (callback.data or "").rsplit(":", 1)[1]
    if code not in REJECT_REASONS:
        await callback.answer()
        return
    university = await us.moderate(session, _ints(callback.data)[0], False, REJECT_REASONS[code])
    await _finish_moderation(callback, bot, session, university, f"❌ Rad etildi: {REJECT_REASONS[code]}")


async def _finish_moderation(
    callback: CallbackQuery, bot: Bot, session: AsyncSession, university: University | None, label: str
) -> None:
    if university is None:
        await callback.answer("Allaqachon ko'rib chiqilgan.", show_alert=True)
        return
    who = html.escape(callback.from_user.full_name if callback.from_user else "")
    if isinstance(callback.message, Message) and callback.message.text is not None:
        try:
            await callback.message.edit_text(f"{callback.message.html_text}\n\n<b>Holat:</b> {label} — {who}")
        except Exception as e:  # noqa: BLE001
            logger.debug("Could not update university moderation card: %s", e)
    await callback.answer(label)
    coordinator = await session.get(User, university.coordinator_user_id)
    if coordinator is None or coordinator.platform != "telegram":
        return
    if university.status == UNI_ACTIVE:
        text = f"✅ «{html.escape(university.name)}» platformaga ulandi. Guruhlarni yarating: /universitet"
    else:
        text = f"❌ Universitet ulash so'rovi rad etildi.\nSabab: {html.escape(university.reject_reason or '—')}"
    await _safe_send(bot, coordinator.telegram_id, text)


@router.callback_query(F.data == "uni:groups")
async def cb_groups(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    university = await _active_university(session, user)
    if university is None:
        await callback.answer("Universitet hali ulanmagan.", show_alert=True)
        return
    groups = await us.groups_of(session, university.id)
    if not groups:
        await _reply(callback, "Hali guruh yo'q.", _kb([_btn("➕ Yangi guruh", "uni:newg")]))
        return
    rows = [[_btn(f"👥 {group.name}", f"uni:g:{group.id}")] for group in groups[:90]]
    await _reply(callback, "Guruhni tanlang:", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.regexp(r"^uni:g:\d+$"))
async def cb_group(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    group = await us.own_group(session, user, _ints(callback.data)[0]) if user else None
    if group is None:
        await callback.answer("Guruh topilmadi.", show_alert=True)
        return
    await _reply(callback, await _group_card(session, group), group_kb(group.id))


@router.callback_query(F.data == "uni:newg")
async def cb_new_group(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    if await _active_university(session, user) is None:
        await callback.answer("Universitet hali ulanmagan.", show_alert=True)
        return
    await state.set_state(UniStates.group_name)
    await _reply(callback, "Guruh nomi (masalan: «HQ-101»):")


@router.message(UniStates.group_name, F.text)
async def handle_group_name(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    name = _clean(message.text, 60)
    university = await _active_university(session, user)
    await state.clear()
    if university is None or not name:
        await message.answer("Guruh yaratilmadi.")
        return
    group = await us.create_group(session, university, name)
    if group is None:
        await message.answer(f"Guruh yaratilmadi: ko'pi bilan {us.MAX_GROUPS} ta guruh.")
        return
    await message.answer(
        f"✅ Guruh yaratildi.\n\n{await _group_card(session, group)}\n\nKodni talabalarga yuboring.",
        reply_markup=group_kb(group.id),
    )


@router.callback_query(F.data.regexp(r"^uni:sch:\d+$"))
async def cb_schedule(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    group = await us.own_group(session, user, _ints(callback.data)[0]) if user else None
    if group is None:
        await callback.answer("Guruh topilmadi.", show_alert=True)
        return
    await state.set_state(UniStates.schedule)
    await state.update_data(sch_group=group.id)
    await _reply(callback, f"«{html.escape(group.name)}»\n\n{SCHEDULE_HELP}")


@router.message(UniStates.schedule, F.text)
async def handle_schedule(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    data = await state.get_data()
    group = await us.own_group(session, user, int(str(data.get("sch_group") or 0))) if user else None
    if group is None:
        await state.clear()
        await message.answer("Guruh topilmadi.")
        return
    lessons, errors = us.parse_schedule(message.text or "")
    if not lessons:
        await message.answer("Birorta dars tushunilmadi.\n" + "\n".join(errors[:10]) + "\n\n" + SCHEDULE_HELP)
        return
    await state.clear()
    added = await us.replace_schedule(session, group, lessons)
    warning = ("\n\n⚠️ O'tkazib yuborilgan qatorlar:\n" + "\n".join(errors[:10])) if errors else ""
    await message.answer(
        f"✅ Jadval saqlandi: {added} ta dars.\n\n{us.format_lessons(await us.lessons_of(session, group.id))}{warning}",
        reply_markup=group_kb(group.id),
    )


# ---------------------------------------------------------------- attendance


def attendance_kb(lesson_id: int, students: list[tuple[int, str]], absent: set[int]) -> InlineKeyboardMarkup:
    rows = [
        [_btn(f"{'❌' if user_id in absent else '✅'} {name}", f"uni:at:{lesson_id}:{user_id}")]
        for user_id, name in students
    ]
    rows.append([_btn("💾 Saqlash", f"uni:as:{lesson_id}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _students(session: AsyncSession, group_id: int) -> list[tuple[int, str]]:
    return [(s.user_id, s.full_name) for s in await us.group_students(session, group_id)]


@router.callback_query(F.data.regexp(r"^uni:att:\d+$"))
async def cb_attendance(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    group = await us.own_group(session, user, _ints(callback.data)[0]) if user else None
    if group is None:
        await callback.answer("Guruh topilmadi.", show_alert=True)
        return
    today = today_tashkent()
    lessons = await us.lessons_of(session, group.id, today.weekday())
    if not lessons:
        await callback.answer(f"Bugun ({us.WEEKDAYS[today.weekday()]}) jadvalda dars yo'q.", show_alert=True)
        return
    rows = [[_btn(f"🕘 {lesson.start_time} {lesson.subject}", f"uni:al:{lesson.id}")] for lesson in lessons]
    await _reply(callback, "Qaysi dars uchun davomat?", InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.regexp(r"^uni:al:\d+$"))
async def cb_attendance_lesson(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    found = await us.own_lesson(session, user, _ints(callback.data)[0]) if user else None
    if found is None:
        await callback.answer("Dars topilmadi.", show_alert=True)
        return
    lesson, group = found
    students = await _students(session, group.id)
    if not students:
        await callback.answer("Guruhda hali talaba yo'q.", show_alert=True)
        return
    await state.update_data(att_lesson=lesson.id, att_absent=[])
    await _reply(
        callback,
        f"✅ {html.escape(group.name)} · {lesson.start_time} {html.escape(lesson.subject)} · "
        f"{today_tashkent():%d.%m.%Y}\nKelmaganlarni belgilang:",
        attendance_kb(lesson.id, students, set()),
    )


@router.callback_query(F.data.regexp(r"^uni:at:\d+:\d+$"))
async def cb_attendance_toggle(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    lesson_id, student_id = _ints(callback.data)
    found = await us.own_lesson(session, user, lesson_id) if user else None
    data = await state.get_data()
    if found is None or data.get("att_lesson") != lesson_id:
        await callback.answer("Davomatni qaytadan oching.", show_alert=True)
        return
    absent = {int(x) for x in data.get("att_absent", [])} ^ {student_id}
    await state.update_data(att_absent=sorted(absent))
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(
            reply_markup=attendance_kb(lesson_id, await _students(session, found[1].id), absent)
        )
    await callback.answer()


@router.callback_query(F.data.regexp(r"^uni:as:\d+$"))
async def cb_attendance_save(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    lesson_id = _ints(callback.data)[0]
    found = await us.own_lesson(session, user, lesson_id) if user else None
    data = await state.get_data()
    if found is None or data.get("att_lesson") != lesson_id:
        await callback.answer("Davomatni qaytadan oching.", show_alert=True)
        return
    absent = {int(x) for x in data.get("att_absent", [])}
    await state.update_data(att_lesson=None, att_absent=[])
    present, missing = await us.save_attendance(session, found[0], today_tashkent(), absent)
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            f"💾 Davomat saqlandi · {html.escape(found[1].name)} · {found[0].start_time}: "
            f"keldi {present}, kelmadi {missing}."
        )
    await callback.answer()


@router.callback_query(F.data.regexp(r"^uni:rep:\d+$"))
async def cb_report(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    group = await us.own_group(session, user, _ints(callback.data)[0]) if user else None
    if group is None:
        await callback.answer("Guruh topilmadi.", show_alert=True)
        return
    month = us.month_key(today_tashkent())
    report = await us.attendance_report(session, group, month)
    lines = [f"📊 <b>{html.escape(group.name)}</b> · {month}", ""]
    if not report:
        lines.append("Guruhda hali talaba yo'q.")
    for row in report:
        share = f" ({round(100 * row.present / row.lessons)}%)" if row.lessons else ""
        lines.append(f"• {html.escape(row.student.full_name)}: {row.present}/{row.lessons}{share}")
    await _reply(callback, "\n".join(lines)[:4000], group_kb(group.id))


# ================================================================ students


@router.message(Command("talaba"))
async def handle_student_join(
    message: Message, command: CommandObject, state: FSMContext, user: User | None = None
) -> None:
    if user is None:
        return
    if not command.args:
        await message.answer("Koordinator bergan kodni yozing: <code>/talaba KOD</code>")
        return
    await state.clear()
    await state.set_state(UniStates.student_name)
    await state.update_data(uni_code=command.args.strip())
    await message.answer("Ism-familiyangizni universitet ro'yxatidagidek yozing:")


@router.message(UniStates.student_name, F.text)
async def handle_student_name(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    data = await state.get_data()
    full_name = _clean(message.text, 120)
    if user is None or len(full_name) < 3:
        await message.answer("Ism-familiyani to'liq yozing.")
        return
    await state.clear()
    code, group = await us.join(session, user, str(data.get("uni_code") or ""), full_name)
    if code == "already":
        await message.answer("Siz bu universitetning guruhiga allaqachon qo'shilgansiz. Jadval: /jadval")
        return
    if code != "ok" or group is None:
        await message.answer("Bunday kodli guruh topilmadi.")
        return
    await message.answer(f"✅ Siz «{html.escape(group.name)}» guruhiga qo'shildingiz. Dars jadvali: /jadval")


@router.message(Command("jadval"))
async def handle_my_schedule(message: Message, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        return
    groups = await us.memberships(session, user)
    if not groups:
        await message.answer("Siz hali universitet guruhida emassiz. Koordinator bergan kod bilan: <code>/talaba KOD</code>")
        return
    today = today_tashkent()
    for group, university in groups:
        lessons = await us.lessons_of(session, group.id, today.weekday())
        today_text = us.format_lessons(lessons, by_day=False) if lessons else "Bugun dars yo'q."
        mine = next(
            (r for r in await us.attendance_report(session, group, us.month_key(today)) if r.student.user_id == user.id),
            None,
        )
        attendance = f"\n\n📋 Shu oy davomatingiz: {mine.present}/{mine.lessons}" if mine and mine.lessons else ""
        await message.answer(
            f"🏛 {html.escape(university.name)} · 👥 {html.escape(group.name)}\n\n"
            f"<b>Bugun, {us.WEEKDAYS[today.weekday()]}:</b>\n{today_text}{attendance}",
            reply_markup=_kb([_btn("📅 Haftalik jadval", f"uni:wk:{group.id}")]),
        )


@router.callback_query(F.data.regexp(r"^uni:wk:\d+$"))
async def cb_week(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    group_id = _ints(callback.data)[0]
    if not any(group.id == group_id for group, _ in await us.memberships(session, user)):
        await callback.answer("Siz bu guruhda emassiz.", show_alert=True)
        return
    await _reply(callback, us.format_lessons(await us.lessons_of(session, group_id)))

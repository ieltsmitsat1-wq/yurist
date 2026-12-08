"""Xodimlar boshqaruvi (F11): /xodimlar menu, tasks with accept/reject/done, Keldim/Ketdim by location."""

import html
import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.keyboards import main_menu_kb
from app.db.models.hr import (
    ROLE_MANAGER,
    TASK_ACCEPTED,
    TASK_CANCELLED,
    TASK_DONE,
    TASK_REJECTED,
    HrCompany,
    HrEmployee,
    HrTask,
)
from app.db.models.user import User
from app.services import hr_service as hr
from app.services.finance_service import month_bounds
from app.services.push_service import today_tashkent

logger = logging.getLogger(__name__)

router = Router(name="hr_router")
router.message.filter(F.chat.type == "private")

CANCEL_TEXT = "◀️ Bekor qilish"
LOCATION_TEXT = "📍 Joylashuvni yuborish"


class HrStates(StatesGroup):
    company_name = State()
    join_code = State()
    join_name = State()
    task_text = State()
    work_start = State()
    office_location = State()
    checkin_location = State()
    checkout_location = State()


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def _kb(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=list(rows))


def location_kb() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=LOCATION_TEXT, request_location=True)], [KeyboardButton(text=CANCEL_TEXT)]],
        resize_keyboard=True,
        one_time_keyboard=True,
    )


def manager_kb() -> InlineKeyboardMarkup:
    return _kb(
        [_btn("📝 Topshiriq berish", "hr:task")],
        [_btn("👥 Xodimlar", "hr:staff"), _btn("📊 Bugungi davomat", "hr:today")],
        [_btn("📈 KPI (shu oy)", "hr:kpi"), _btn("📋 Ochiq topshiriqlar", "hr:open")],
        [_btn("📍 Ofis joylashuvi", "hr:office"), _btn("⏰ Ish boshlanishi", "hr:start")],
    )


def employee_kb() -> InlineKeyboardMarkup:
    return _kb([_btn("✅ Keldim", "hr:in"), _btn("🚪 Ketdim", "hr:out")], [_btn("📋 Topshiriqlarim", "hr:mytasks")])


def assignee_task_kb(task: HrTask) -> InlineKeyboardMarkup | None:
    if task.status == "pending":
        return _kb([_btn("✅ Qabul qilaman", f"hr:t:{task.id}:{TASK_ACCEPTED}"), _btn("❌ Rad etaman", f"hr:t:{task.id}:{TASK_REJECTED}")])
    if task.status == TASK_ACCEPTED:
        return _kb([_btn("🏁 Bajarildi", f"hr:t:{task.id}:{TASK_DONE}")])
    return None


def _lang(user: User | None) -> str:
    return user.language if user is not None else "uz"


async def _membership(session: AsyncSession, user: User | None) -> tuple[HrCompany, HrEmployee] | None:
    return await hr.get_membership(session, user) if user is not None else None


async def _reply(callback: CallbackQuery, text: str, markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None) -> None:
    if isinstance(callback.message, Message):
        await callback.message.answer(text, reply_markup=markup)
    await callback.answer()


async def _notify(bot: Bot | None, telegram_id: int, text: str, markup: InlineKeyboardMarkup | None = None) -> None:
    if bot is None:
        return
    try:
        await bot.send_message(telegram_id, text, reply_markup=markup)
    except Exception as exc:  # noqa: BLE001 - the main action already succeeded
        logger.warning("HR notification to %d failed: %s", telegram_id, exc)


# ---------------------------------------------------------------- menu


@router.message(Command("xodimlar"))
async def handle_hr_menu(message: Message, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        return
    membership = await _membership(session, user)
    if membership is None:
        await message.answer(
            "👥 <b>Xodimlar boshqaruvi</b>\n\nButun jamoangiz bitta Telegram ichida: topshiriqlar, davomat va KPI.\n\n"
            "Rahbar bo'lsangiz korxona yarating; xodim bo'lsangiz rahbardan olgan kod bilan qo'shiling.",
            reply_markup=_kb([_btn("🏢 Korxona yaratish", "hr:create")], [_btn("🔗 Kod bilan qo'shilish", "hr:join")]),
        )
        return
    company, employee = membership
    if employee.role == ROLE_MANAGER:
        office = "belgilangan" if company.office_lat is not None else "belgilanmagan ⚠️"
        await message.answer(
            f"🏢 <b>{html.escape(company.name)}</b> · rahbar\n"
            f"Ish boshlanishi: {company.work_start.strftime('%H:%M')} · Ofis: {office}\n"
            f"Xodim qo'shish kodi: <code>/xodimlar</code> → «Kod bilan qo'shilish» → <code>{company.invite_code}</code>",
            reply_markup=manager_kb(),
        )
    else:
        await message.answer(
            f"🏢 <b>{html.escape(company.name)}</b> · {html.escape(employee.display_name)}", reply_markup=employee_kb()
        )


# ---------------------------------------------------------------- onboarding


@router.callback_query(F.data == "hr:create")
async def cb_create(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(HrStates.company_name)
    await _reply(callback, "Korxona nomini yozing:")


@router.message(HrStates.company_name, F.text)
async def handle_company_name(message: Message, state: FSMContext, session: AsyncSession, user: User | None = None) -> None:
    if user is None or not message.text:
        return
    await state.clear()
    company = await hr.create_company(session, user, message.text)
    await message.answer(
        f"✅ «{html.escape(company.name)}» yaratildi. Siz rahbarsiz.\n\n"
        f"Xodimlar /xodimlar → «Kod bilan qo'shilish» orqali shu kodni kiritadi: <code>{company.invite_code}</code>\n\n"
        "Davomat uchun avval «📍 Ofis joylashuvi»ni belgilang.",
        reply_markup=manager_kb(),
    )


@router.callback_query(F.data == "hr:join")
async def cb_join(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(HrStates.join_code)
    await _reply(callback, "Rahbardan olgan korxona kodini yuboring:")


@router.message(HrStates.join_code, F.text)
async def handle_join_code(message: Message, state: FSMContext) -> None:
    await state.update_data(code=(message.text or "").strip())
    await state.set_state(HrStates.join_name)
    await message.answer("Ismingiz va familiyangizni yozing (rahbar sizni shu nom bilan ko'radi):")


@router.message(HrStates.join_name, F.text)
async def handle_join_name(message: Message, state: FSMContext, session: AsyncSession, user: User | None = None) -> None:
    if user is None or not message.text:
        return
    code = str((await state.get_data()).get("code", ""))
    await state.clear()
    company = await hr.join_company(session, user, code, message.text)
    if company is None:
        await message.answer("Bunday kodli korxona topilmadi. Kodni tekshirib, /xodimlar orqali qayta urinib ko'ring.")
        return
    await message.answer(f"✅ Siz «{html.escape(company.name)}» jamoasiga qo'shildingiz.", reply_markup=employee_kb())
    ids = await hr.telegram_ids(session, await hr.manager_user_ids(session, company.id))
    for telegram_id in ids.values():
        await _notify(message.bot, telegram_id, f"👤 Yangi xodim qo'shildi: {html.escape(message.text.strip())}")


# ---------------------------------------------------------------- manager


async def _require_manager(callback: CallbackQuery, session: AsyncSession, user: User | None) -> HrCompany | None:
    membership = await _membership(session, user)
    if membership is None or membership[1].role != ROLE_MANAGER:
        await callback.answer("Bu faqat rahbar uchun", show_alert=True)
        return None
    return membership[0]


@router.callback_query(F.data == "hr:task")
async def cb_task(callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None) -> None:
    if await _require_manager(callback, session, user) is None:
        return
    await state.set_state(HrStates.task_text)
    await _reply(
        callback,
        "Topshiriqni xodim ismi bilan boshlab yozing, masalan:\n"
        "<code>Ali, savdo hisobotini juma 18:00 gacha topshir</code>\n"
        "<code>Nodiraga ertaga omborni sanab chiqish</code>\n\n"
        "Muddat: bugun / ertaga / hafta kuni / 25.12, vaqt ixtiyoriy (bo'lmasa 18:00).",
    )


@router.message(HrStates.task_text, F.text)
async def handle_task_text(message: Message, state: FSMContext, session: AsyncSession, user: User | None = None) -> None:
    if user is None or not message.text:
        return
    membership = await _membership(session, user)
    if membership is None or membership[1].role != ROLE_MANAGER:
        await state.clear()
        return
    company = membership[0]
    employees = [e for e in await hr.list_employees(session, company.id) if e.user_id != user.id]
    match = hr.match_assignee(message.text, employees)
    if match is None or not match[1]:
        names = ", ".join(html.escape(e.display_name) for e in employees) or "hali xodim yo'q"
        await message.answer(f"Xodimni topa olmadim. Matnni ism bilan boshlang.\nXodimlar: {names}")
        return
    await state.clear()
    assignee, title = match
    task = await hr.create_task(session, company, user, assignee, title, hr.parse_due(title))
    await message.answer(
        f"Topshiriq yuborildi:\n{hr.format_task(task, assignee.display_name)}",
        reply_markup=_kb([_btn("🚫 Bekor qilish", f"hr:t:{task.id}:{TASK_CANCELLED}")]),
    )
    ids = await hr.telegram_ids(session, [assignee.user_id])
    await _notify(
        message.bot,
        ids[assignee.user_id],
        f"📥 Yangi topshiriq ({html.escape(membership[1].display_name)}):\n{hr.format_task(task)}",
        assignee_task_kb(task),
    )


@router.callback_query(F.data == "hr:staff")
async def cb_staff(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    company = await _require_manager(callback, session, user)
    if company is None:
        return
    employees = await hr.list_employees(session, company.id)
    lines = [f"👥 <b>{html.escape(company.name)}</b> ({len(employees)})", ""]
    lines += [f"{'👑' if e.role == ROLE_MANAGER else '•'} {html.escape(e.display_name)}" for e in employees]
    lines += ["", f"Qo'shilish kodi: <code>{company.invite_code}</code>"]
    await _reply(callback, "\n".join(lines))


@router.callback_query(F.data == "hr:today")
async def cb_today(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    company = await _require_manager(callback, session, user)
    if company is None:
        return
    day = today_tashkent()
    await _reply(callback, hr.format_attendance(company, day, await hr.day_attendance(session, company.id, day)))


@router.callback_query(F.data == "hr:kpi")
async def cb_kpi(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    company = await _require_manager(callback, session, user)
    if company is None:
        return
    start, end = month_bounds(today_tashkent())
    rows = await hr.kpi(session, company.id, start, end)
    await _reply(callback, hr.format_kpi(f"{company.name}: KPI {start.strftime('%m.%Y')}", rows))


@router.callback_query(F.data == "hr:open")
async def cb_open_tasks(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    company = await _require_manager(callback, session, user)
    if company is None:
        return
    names = {e.user_id: e.display_name for e in await hr.list_employees(session, company.id)}
    lines = ["📋 <b>Ochiq topshiriqlar</b>", ""]
    for employee_id, name in names.items():
        for task in await hr.open_tasks_for(session, employee_id):
            if task.company_id == company.id:
                lines.append(hr.format_task(task, name) + "\n")
    await _reply(callback, "\n".join(lines) if len(lines) > 2 else "Ochiq topshiriqlar yo'q.")


@router.callback_query(F.data == "hr:office")
async def cb_office(callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None) -> None:
    if await _require_manager(callback, session, user) is None:
        return
    await state.set_state(HrStates.office_location)
    await _reply(callback, "Ofisda turib joylashuvingizni yuboring. «Keldim» tugmasi shu joydan 150 m ichida ishlaydi.", location_kb())


@router.callback_query(F.data == "hr:start")
async def cb_start(callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None) -> None:
    if await _require_manager(callback, session, user) is None:
        return
    await state.set_state(HrStates.work_start)
    await _reply(callback, "Ish boshlanish vaqtini yozing (masalan <code>09:00</code>). 10 daqiqadan keyin kelgan xodim «kechikdi» hisoblanadi.")


@router.message(HrStates.work_start, F.text)
async def handle_work_start(message: Message, state: FSMContext, session: AsyncSession, user: User | None = None) -> None:
    value = hr.parse_work_start(message.text or "")
    membership = await _membership(session, user)
    if value is None or membership is None or membership[1].role != ROLE_MANAGER:
        await message.answer("Vaqtni <code>09:00</code> ko'rinishida yozing.")
        return
    await state.clear()
    membership[0].work_start = value
    await session.commit()
    await message.answer(f"✅ Ish boshlanishi: {value.strftime('%H:%M')}")


# ---------------------------------------------------------------- employee


@router.callback_query(F.data.in_({"hr:in", "hr:out"}))
async def cb_check(callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None) -> None:
    if await _membership(session, user) is None:
        await callback.answer("Siz hali korxonaga qo'shilmagansiz", show_alert=True)
        return
    checking_in = callback.data == "hr:in"
    await state.set_state(HrStates.checkin_location if checking_in else HrStates.checkout_location)
    await _reply(callback, "Ish joyida turib joylashuvingizni yuboring 👇", location_kb())


@router.callback_query(F.data == "hr:mytasks")
async def cb_my_tasks(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    tasks = await hr.open_tasks_for(session, user.id)
    if not tasks:
        await _reply(callback, "Ochiq topshiriqlaringiz yo'q 👍")
        return
    await callback.answer()
    if isinstance(callback.message, Message):
        for task in tasks:
            await callback.message.answer(hr.format_task(task), reply_markup=assignee_task_kb(task))


@router.message(
    F.text == CANCEL_TEXT,
    HrStates.office_location,
)
@router.message(F.text == CANCEL_TEXT, HrStates.checkin_location)
@router.message(F.text == CANCEL_TEXT, HrStates.checkout_location)
async def handle_location_cancel(message: Message, state: FSMContext, user: User | None = None) -> None:
    await state.clear()
    await message.answer("Bekor qilindi.", reply_markup=main_menu_kb(_lang(user)))


@router.message(F.location, HrStates.office_location)
@router.message(F.location, HrStates.checkin_location)
@router.message(F.location, HrStates.checkout_location)
async def handle_location(message: Message, state: FSMContext, session: AsyncSession, user: User | None = None) -> None:
    if user is None or message.location is None:
        return
    if message.forward_origin is not None:
        await message.answer("Uzatilgan joylashuv qabul qilinmaydi. Tugma orqali o'z joylashuvingizni yuboring.")
        return
    current = await state.get_state()
    await state.clear()
    membership = await _membership(session, user)
    menu = main_menu_kb(_lang(user))
    if membership is None:
        await message.answer("Siz korxonaga qo'shilmagansiz.", reply_markup=menu)
        return
    company, employee = membership
    lat, lon = message.location.latitude, message.location.longitude

    if current == HrStates.office_location.state:
        if employee.role != ROLE_MANAGER:
            return
        await hr.set_office(session, company, lat, lon)
        await message.answer(f"✅ Ofis joylashuvi saqlandi (radius {company.office_radius_m} m).", reply_markup=menu)
        return

    checking_in = current == HrStates.checkin_location.state
    result = await (hr.check_in if checking_in else hr.check_out)(session, company, user.id, lat, lon)
    texts = {
        "no_office": "Rahbar hali ofis joylashuvini belgilamagan.",
        "outside": f"❌ Siz ish joyidan {result.distance} m uzoqdasiz. Tugma faqat ofis hududida ishlaydi.",
        "not_checked_in": "Bugun «Keldim» belgilanmagan.",
    }
    if result.status in texts:
        await message.answer(texts[result.status], reply_markup=menu)
        return
    at = hr.fmt_local(result.at) if result.at else ""
    if result.status == "already":
        await message.answer(f"Siz bugun allaqachon kelgansiz ({at}).", reply_markup=menu)
        return
    if not checking_in:
        await message.answer(f"🚪 Ketdingiz: {at}. Yaxshi dam oling!", reply_markup=menu)
        return
    note = " ⏰ (kechikish)" if result.status == "late" else ""
    await message.answer(f"✅ Keldingiz: {at}, ofis{note}", reply_markup=menu)


# ---------------------------------------------------------------- task status


@router.callback_query(F.data.regexp(r"^hr:t:\d+:(accepted|rejected|done|cancelled)$"))
async def cb_task_status(callback: CallbackQuery, session: AsyncSession, user: User | None = None) -> None:
    if user is None:
        await callback.answer()
        return
    _, _, raw_id, status = (callback.data or "").split(":")
    task = await hr.change_task_status(session, user, int(raw_id), status)
    if task is None:
        await callback.answer("Bu amalni bajarib bo'lmaydi", show_alert=True)
        return
    if isinstance(callback.message, Message):
        markup = assignee_task_kb(task) if status != TASK_CANCELLED else None
        await callback.message.edit_text(hr.format_task(task), reply_markup=markup)
    await callback.answer(hr.TASK_STATUS_LABELS[task.status])

    # Tell the other side.
    ids = await hr.telegram_ids(session, [task.creator_user_id, task.assignee_user_id])
    if status == TASK_CANCELLED:
        await _notify(callback.bot, ids[task.assignee_user_id], f"🚫 Topshiriq bekor qilindi:\n{hr.format_task(task)}")
        return
    employee = await hr.get_employee(session, task.company_id, task.assignee_user_id)
    who = html.escape(employee.display_name) if employee else "Xodim"
    verb = {TASK_ACCEPTED: "qabul qildi", TASK_REJECTED: "rad etdi", TASK_DONE: "bajardi"}[status]
    if status == TASK_DONE and task.due_at is not None and task.done_at is not None:
        verb += " (muddatida)" if hr.as_aware(task.done_at) <= hr.as_aware(task.due_at) else " (muddati o'tib)"
    await _notify(callback.bot, ids[task.creator_user_id], f"{who} topshiriqni {verb}:\n{hr.format_task(task)}")

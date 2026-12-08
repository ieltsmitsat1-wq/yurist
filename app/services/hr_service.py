"""Staff management (F11): companies, tasks from free text, geofenced attendance, daily report, KPI."""

import html
import logging
import math
import re
import secrets
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.hr import (
    ROLE_EMPLOYEE,
    ROLE_MANAGER,
    TASK_ACCEPTED,
    TASK_CANCELLED,
    TASK_DONE,
    TASK_OPEN_STATUSES,
    TASK_PENDING,
    TASK_REJECTED,
    HrAttendance,
    HrCompany,
    HrEmployee,
    HrTask,
)
from app.db.models.user import User
from app.services.push_service import TASHKENT_TZ

logger = logging.getLogger(__name__)

DEFAULT_TASK_TIME = time(18, 0)
REMIND_BEFORE = timedelta(hours=2)
REPORT_AFTER_START = timedelta(hours=1)

SendText = Callable[[int, str], Awaitable[object]]

TASK_STATUS_LABELS = {
    TASK_PENDING: "⏳ Kutilmoqda",
    TASK_ACCEPTED: "🔧 Bajarilmoqda",
    TASK_REJECTED: "❌ Rad etildi",
    TASK_DONE: "✅ Bajarildi",
    TASK_CANCELLED: "🚫 Bekor qilindi",
}

_WEEKDAYS = ("dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba")
_WEEKDAY_RE = re.compile(r"\b(" + "|".join(_WEEKDAYS) + r")\w*", re.IGNORECASE)
_RELATIVE_RE = re.compile(r"\b(bugun|ertaga|indinga)\w*", re.IGNORECASE)
_TIME_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
_DATE_RE = re.compile(r"\b(\d{1,2})[./](\d{1,2})(?:[./](\d{4}))?\b")


def now_utc() -> datetime:
    return datetime.now(UTC)


def as_aware(value: datetime) -> datetime:
    """SQLite drops tzinfo; stored values are UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def fmt_local(value: datetime) -> str:
    return as_aware(value).astimezone(TASHKENT_TZ).strftime("%d.%m %H:%M")


# ---------------------------------------------------------------- companies


async def create_company(session: AsyncSession, owner: User, name: str) -> HrCompany:
    company = HrCompany(owner_user_id=owner.id, name=name.strip()[:150] or "Korxona", invite_code=secrets.token_hex(4).upper())
    session.add(company)
    await session.flush()
    session.add(
        HrEmployee(
            company_id=company.id, user_id=owner.id, display_name=(owner.full_name or "Rahbar")[:100], role=ROLE_MANAGER
        )
    )
    await session.commit()
    return company


async def join_company(session: AsyncSession, user: User, code: str, display_name: str) -> HrCompany | None:
    res = await session.execute(select(HrCompany).where(HrCompany.invite_code == code.strip().upper()))
    company = res.scalar_one_or_none()
    if company is None:
        return None
    existing = await get_employee(session, company.id, user.id)
    if existing is None:
        session.add(HrEmployee(company_id=company.id, user_id=user.id, display_name=display_name.strip()[:100] or "Xodim"))
    else:
        existing.is_active = True
    await session.commit()
    return company


async def get_employee(session: AsyncSession, company_id: int, user_id: int) -> HrEmployee | None:
    res = await session.execute(
        select(HrEmployee).where(HrEmployee.company_id == company_id, HrEmployee.user_id == user_id)
    )
    return res.scalar_one_or_none()


async def get_membership(session: AsyncSession, user: User) -> tuple[HrCompany, HrEmployee] | None:
    """The user's company (the most recently joined one if several)."""
    res = await session.execute(
        select(HrCompany, HrEmployee)
        .join(HrEmployee, HrEmployee.company_id == HrCompany.id)
        .where(HrEmployee.user_id == user.id, HrEmployee.is_active.is_(True))
        .order_by(HrEmployee.id.desc())
        .limit(1)
    )
    row = res.first()
    return (row[0], row[1]) if row else None


async def list_employees(session: AsyncSession, company_id: int) -> Sequence[HrEmployee]:
    res = await session.execute(
        select(HrEmployee)
        .where(HrEmployee.company_id == company_id, HrEmployee.is_active.is_(True))
        .order_by(HrEmployee.role.desc(), HrEmployee.display_name)
    )
    return res.scalars().all()


async def telegram_ids(session: AsyncSession, user_ids: Sequence[int]) -> dict[int, int]:
    if not user_ids:
        return {}
    res = await session.execute(select(User.id, User.telegram_id).where(User.id.in_(user_ids)))
    return {int(uid): int(tg) for uid, tg in res.all()}


async def manager_user_ids(session: AsyncSession, company_id: int) -> list[int]:
    res = await session.execute(
        select(HrEmployee.user_id).where(
            HrEmployee.company_id == company_id, HrEmployee.role == ROLE_MANAGER, HrEmployee.is_active.is_(True)
        )
    )
    return [int(x) for x in res.scalars().all()]


async def set_office(session: AsyncSession, company: HrCompany, lat: float, lon: float) -> None:
    company.office_lat, company.office_lon = lat, lon
    await session.commit()


def parse_work_start(text: str) -> time | None:
    match = _TIME_RE.search(text)
    return time(int(match.group(1)), int(match.group(2))) if match else None


# ---------------------------------------------------------------- tasks


def parse_due(text: str, now: datetime | None = None) -> datetime | None:
    """Deadline from "juma 18:00", "ertaga", "25.12 10:00"; default time 18:00. None if no date words."""
    now_local = (now or now_utc()).astimezone(TASHKENT_TZ)
    today = now_local.date()
    time_match = _TIME_RE.search(text)
    due_time = time(int(time_match.group(1)), int(time_match.group(2))) if time_match else DEFAULT_TASK_TIME
    day: date | None = None

    if (m := _DATE_RE.search(text)) is not None:
        try:
            day = date(int(m.group(3) or today.year), int(m.group(2)), int(m.group(1)))
        except ValueError:
            day = None
        if day is not None and not m.group(3) and day < today:
            day = day.replace(year=day.year + 1)
    elif (m := _RELATIVE_RE.search(text)) is not None:
        day = today + timedelta(days={"bugun": 0, "ertaga": 1, "indinga": 2}[m.group(1).lower()])
    elif (m := _WEEKDAY_RE.search(text)) is not None:
        target = _WEEKDAYS.index(m.group(1).lower())
        day = today + timedelta(days=(target - today.weekday()) % 7)
        if day == today and due_time <= now_local.time():
            day += timedelta(days=7)
    elif time_match:
        day = today if due_time > now_local.time() else today + timedelta(days=1)

    if day is None:
        return None
    return datetime.combine(day, due_time, tzinfo=TASHKENT_TZ)


def match_assignee(text: str, employees: Sequence[HrEmployee]) -> tuple[HrEmployee, str] | None:
    """Find the employee named at the start ("Ali, ...", "Aliga ...") and return the rest of the text."""
    lowered = text.strip().lower()
    best: tuple[HrEmployee, int] | None = None
    for employee in employees:
        names = {employee.display_name.lower(), employee.display_name.split()[0].lower()}
        for name in names:
            for form in (name, f"{name}ga", f"{name}ka", f"{name}qa"):
                if not lowered.startswith(form):
                    continue
                boundary = len(lowered) == len(form) or not lowered[len(form)].isalnum()
                if boundary and (best is None or len(form) > best[1]):
                    best = (employee, len(form))
    if best is None:
        return None
    rest = text.strip()[best[1] :].lstrip(" ,:;-—")
    return best[0], rest


async def create_task(
    session: AsyncSession, company: HrCompany, creator: User, assignee: HrEmployee, title: str, due_at: datetime | None
) -> HrTask:
    task = HrTask(
        company_id=company.id,
        creator_user_id=creator.id,
        assignee_user_id=assignee.user_id,
        title=title.strip()[:500],
        due_at=due_at.astimezone(UTC) if due_at else None,
    )
    session.add(task)
    await session.commit()
    await session.refresh(task)
    return task


_ALLOWED: dict[str, tuple[tuple[str, ...], str]] = {
    # new status: (from statuses, who may set it)
    TASK_ACCEPTED: ((TASK_PENDING,), "assignee"),
    TASK_REJECTED: ((TASK_PENDING,), "assignee"),
    TASK_DONE: ((TASK_PENDING, TASK_ACCEPTED), "assignee"),
    TASK_CANCELLED: (TASK_OPEN_STATUSES, "creator"),
}


async def change_task_status(session: AsyncSession, user: User, task_id: int, status: str) -> HrTask | None:
    """Apply a status change if this user may make it from the task's current status."""
    task = await session.get(HrTask, task_id)
    rule = _ALLOWED.get(status)
    if task is None or rule is None or task.status not in rule[0]:
        return None
    actor = task.assignee_user_id if rule[1] == "assignee" else task.creator_user_id
    if actor != user.id:
        return None
    task.status = status
    if status == TASK_DONE:
        task.done_at = now_utc()
    await session.commit()
    return task


def format_task(task: HrTask, assignee_name: str | None = None) -> str:
    lines = [f"📝 <b>{html.escape(task.title)}</b>"]
    if assignee_name:
        lines.append(f"👤 {html.escape(assignee_name)}")
    if task.due_at:
        lines.append(f"⏰ Muddat: {fmt_local(task.due_at)}")
    lines.append(TASK_STATUS_LABELS[task.status])
    return "\n".join(lines)


async def open_tasks_for(session: AsyncSession, user_id: int) -> Sequence[HrTask]:
    res = await session.execute(
        select(HrTask)
        .where(HrTask.assignee_user_id == user_id, HrTask.status.in_(TASK_OPEN_STATUSES))
        .order_by(HrTask.due_at.is_(None), HrTask.due_at, HrTask.id)
    )
    return res.scalars().all()


async def send_task_reminders(session: AsyncSession, send: SendText, now: datetime | None = None) -> int:
    """"Muddatga 2 soat qoldi" to assignees of open tasks due within two hours."""
    now = (now or now_utc()).astimezone(UTC)
    res = await session.execute(
        select(HrTask).where(
            HrTask.status.in_(TASK_OPEN_STATUSES),
            HrTask.reminded.is_(False),
            HrTask.due_at.is_not(None),
            HrTask.due_at > now,
            HrTask.due_at <= now + REMIND_BEFORE,
        )
    )
    tasks = res.scalars().all()
    ids = await telegram_ids(session, [t.assignee_user_id for t in tasks])
    sent = 0
    for task in tasks:
        assert task.due_at is not None
        left = as_aware(task.due_at) - now
        text = f"⏰ Muddatga {max(1, round(left.total_seconds() / 60))} daqiqa qoldi:\n{format_task(task)}"
        try:
            await send(ids[task.assignee_user_id], text)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Task %d reminder failed: %s", task.id, exc)
            continue
        task.reminded = True
        await session.commit()
        sent += 1
    return sent


# ---------------------------------------------------------------- attendance


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> int:
    """Great-circle distance in metres (haversine)."""
    r = 6_371_000
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)))


@dataclass(frozen=True)
class CheckResult:
    status: str  # ok | late | outside | already | no_office | not_checked_in
    distance: int = 0
    at: datetime | None = None


def _within_office(company: HrCompany, lat: float, lon: float) -> tuple[bool, int] | None:
    if company.office_lat is None or company.office_lon is None:
        return None
    dist = distance_m(company.office_lat, company.office_lon, lat, lon)
    return dist <= company.office_radius_m, dist


async def _attendance(session: AsyncSession, company_id: int, user_id: int, day: date) -> HrAttendance | None:
    res = await session.execute(
        select(HrAttendance).where(
            HrAttendance.company_id == company_id, HrAttendance.user_id == user_id, HrAttendance.work_date == day
        )
    )
    return res.scalar_one_or_none()


async def check_in(
    session: AsyncSession, company: HrCompany, user_id: int, lat: float, lon: float, now: datetime | None = None
) -> CheckResult:
    now = now or now_utc()
    inside = _within_office(company, lat, lon)
    if inside is None:
        return CheckResult("no_office")
    if not inside[0]:
        return CheckResult("outside", inside[1])
    local = now.astimezone(TASHKENT_TZ)
    existing = await _attendance(session, company.id, user_id, local.date())
    if existing is not None:
        return CheckResult("already", inside[1], as_aware(existing.checked_in_at))
    deadline = datetime.combine(local.date(), company.work_start, tzinfo=TASHKENT_TZ) + timedelta(
        minutes=company.late_grace_minutes
    )
    late = local > deadline
    session.add(
        HrAttendance(
            company_id=company.id,
            user_id=user_id,
            work_date=local.date(),
            checked_in_at=now.astimezone(UTC),
            is_late=late,
            distance_m=inside[1],
        )
    )
    await session.commit()
    return CheckResult("late" if late else "ok", inside[1], now)


async def check_out(
    session: AsyncSession, company: HrCompany, user_id: int, lat: float, lon: float, now: datetime | None = None
) -> CheckResult:
    now = now or now_utc()
    inside = _within_office(company, lat, lon)
    if inside is None:
        return CheckResult("no_office")
    if not inside[0]:
        return CheckResult("outside", inside[1])
    record = await _attendance(session, company.id, user_id, now.astimezone(TASHKENT_TZ).date())
    if record is None:
        return CheckResult("not_checked_in", inside[1])
    record.checked_out_at = now.astimezone(UTC)
    await session.commit()
    return CheckResult("ok", inside[1], now)


async def day_attendance(
    session: AsyncSession, company_id: int, day: date
) -> list[tuple[HrEmployee, HrAttendance | None]]:
    employees = [e for e in await list_employees(session, company_id) if e.role == ROLE_EMPLOYEE]
    res = await session.execute(
        select(HrAttendance).where(HrAttendance.company_id == company_id, HrAttendance.work_date == day)
    )
    by_user = {a.user_id: a for a in res.scalars().all()}
    return [(e, by_user.get(e.user_id)) for e in employees]


def format_attendance(company: HrCompany, day: date, rows: list[tuple[HrEmployee, HrAttendance | None]]) -> str:
    came = [(e, a) for e, a in rows if a is not None and not a.is_late]
    late = [(e, a) for e, a in rows if a is not None and a.is_late]
    absent = [e for e, a in rows if a is None]

    def hm(a: HrAttendance) -> str:
        return as_aware(a.checked_in_at).astimezone(TASHKENT_TZ).strftime("%H:%M")

    lines = [f"📊 <b>{html.escape(company.name)}: davomat {day.strftime('%d.%m.%Y')}</b>", ""]
    lines.append(f"✅ Keldi ({len(came)}): " + (", ".join(f"{html.escape(e.display_name)} {hm(a)}" for e, a in came) or "—"))
    lines.append(f"⏰ Kechikdi ({len(late)}): " + (", ".join(f"{html.escape(e.display_name)} {hm(a)}" for e, a in late) or "—"))
    lines.append(f"❌ Kelmadi ({len(absent)}): " + (", ".join(html.escape(e.display_name) for e in absent) or "—"))
    return "\n".join(lines)


async def send_attendance_reports(session: AsyncSession, send: SendText, now: datetime | None = None) -> int:
    """Once a day (Mon–Sat), an hour after work starts, send managers who came / was late / is absent."""
    now = now or now_utc()
    local = now.astimezone(TASHKENT_TZ)
    if local.weekday() == 6:
        return 0
    res = await session.execute(select(HrCompany).where(HrCompany.daily_report.is_(True)))
    sent = 0
    for company in res.scalars().all():
        if company.last_report_on == local.date():
            continue
        due = datetime.combine(local.date(), company.work_start, tzinfo=TASHKENT_TZ) + REPORT_AFTER_START
        if local < due:
            continue
        rows = await day_attendance(session, company.id, local.date())
        company.last_report_on = local.date()
        await session.commit()
        if not rows:
            continue
        text = format_attendance(company, local.date(), rows)
        ids = await telegram_ids(session, await manager_user_ids(session, company.id))
        # The manager linked these Telegram groups to the company (F17): the report goes there too.
        from app.db.models.group_chat import LINK_HR
        from app.services.group_service import linked_chat_ids

        chats = list(ids.values()) + await linked_chat_ids(session, LINK_HR, company.id)
        for chat_id in chats:
            try:
                await send(chat_id, text)
                sent += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("Attendance report for company %d failed: %s", company.id, exc)
    return sent


# ---------------------------------------------------------------- KPI


@dataclass
class EmployeeKpi:
    name: str
    tasks: int = 0
    done: int = 0
    on_time: int = 0
    overdue_open: int = 0
    days_present: int = 0
    days_late: int = 0


async def kpi(
    session: AsyncSession, company_id: int, start: date, end: date, now: datetime | None = None
) -> list[EmployeeKpi]:
    """Per-employee task and attendance figures for start <= day < end."""
    now = (now or now_utc()).astimezone(UTC)
    start_dt = datetime.combine(start, time(0), tzinfo=TASHKENT_TZ).astimezone(UTC)
    end_dt = datetime.combine(end, time(0), tzinfo=TASHKENT_TZ).astimezone(UTC)
    employees = [e for e in await list_employees(session, company_id) if e.role == ROLE_EMPLOYEE]
    result = {e.user_id: EmployeeKpi(e.display_name) for e in employees}

    tasks = (
        await session.execute(
            select(HrTask).where(
                HrTask.company_id == company_id,
                HrTask.created_at >= start_dt,
                HrTask.created_at < end_dt,
                HrTask.status != TASK_CANCELLED,
            )
        )
    ).scalars().all()
    for task in tasks:
        item = result.get(task.assignee_user_id)
        if item is None:
            continue
        item.tasks += 1
        due = as_aware(task.due_at) if task.due_at else None
        if task.status == TASK_DONE:
            item.done += 1
            if due is None or (task.done_at is not None and as_aware(task.done_at) <= due):
                item.on_time += 1
        elif task.status in TASK_OPEN_STATUSES and due is not None and due < now:
            item.overdue_open += 1

    attendance = (
        await session.execute(
            select(HrAttendance).where(
                HrAttendance.company_id == company_id, HrAttendance.work_date >= start, HrAttendance.work_date < end
            )
        )
    ).scalars().all()
    for record in attendance:
        item = result.get(record.user_id)
        if item is not None:
            item.days_present += 1
            item.days_late += int(record.is_late)
    return list(result.values())


def format_kpi(title: str, rows: list[EmployeeKpi]) -> str:
    lines = [f"📈 <b>{html.escape(title)}</b>", ""]
    if not rows:
        lines.append("Hali xodimlar yo'q.")
    for r in rows:
        on_time = f"{round(100 * r.on_time / r.done)}%" if r.done else "—"
        lines.append(
            f"<b>{html.escape(r.name)}</b>\n"
            f"   Topshiriq: {r.done}/{r.tasks} bajarildi, o'z vaqtida {on_time}, muddati o'tgan {r.overdue_open}\n"
            f"   Davomat: {r.days_present} kun, kechikish {r.days_late}"
        )
    return "\n".join(lines)

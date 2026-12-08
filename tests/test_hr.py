"""Tests for Xodimlar boshqaruvi (F11): companies, task parsing/status, geofenced attendance, reports, KPI."""

from collections.abc import AsyncGenerator
from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models.hr import TASK_ACCEPTED, TASK_CANCELLED, TASK_DONE, TASK_REJECTED, HrEmployee
from app.db.models.user import User
from app.services import hr_service as hr
from app.services.push_service import TASHKENT_TZ

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [t for name, t in Base.metadata.tables.items() if name != "legal_chunks"]

OFFICE = (41.311081, 69.240562)  # Tashkent
NEAR = (41.311500, 69.240900)  # ~55 m away
FAR = (41.320000, 69.250000)  # ~1.3 km away
# Tuesday 08.12.2026
TUESDAY_0850 = datetime(2026, 12, 8, 8, 50, tzinfo=TASHKENT_TZ)


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


async def _user(session: AsyncSession, tg: int, name: str) -> User:
    user = User(telegram_id=tg, full_name=name)
    session.add(user)
    await session.commit()
    return user


async def _team(session: AsyncSession) -> tuple:
    boss = await _user(session, 1, "Rahbar")
    ali = await _user(session, 2, "Ali")
    nodira = await _user(session, 3, "Nodira")
    company = await hr.create_company(session, boss, "Do'kon")
    assert await hr.join_company(session, ali, company.invite_code.lower(), "Ali Valiyev") is not None
    assert await hr.join_company(session, nodira, company.invite_code, "Nodira") is not None
    await hr.set_office(session, company, *OFFICE)
    return company, boss, ali, nodira


# ---------------------------------------------------------------- parsing


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("savdo hisobotini juma 18:00 gacha topshir", datetime(2026, 12, 11, 18, 0, tzinfo=TASHKENT_TZ)),
        ("ertaga omborni sanash", datetime(2026, 12, 9, 18, 0, tzinfo=TASHKENT_TZ)),
        ("bugun 17:30 gacha", datetime(2026, 12, 8, 17, 30, tzinfo=TASHKENT_TZ)),
        ("25.12 10:00 hisobot", datetime(2026, 12, 25, 10, 0, tzinfo=TASHKENT_TZ)),
        ("seshanbagacha", datetime(2026, 12, 8, 18, 0, tzinfo=TASHKENT_TZ)),  # today is Tuesday, 18:00 not passed
        ("08:00 da kel", datetime(2026, 12, 9, 8, 0, tzinfo=TASHKENT_TZ)),  # time already passed today -> tomorrow
    ],
)
def test_parse_due(text: str, expected: datetime) -> None:
    due = hr.parse_due(text, now=TUESDAY_0850)
    assert due is not None and due == expected


def test_parse_due_none_without_date_words() -> None:
    assert hr.parse_due("hisobotni topshir", now=TUESDAY_0850) is None


def test_match_assignee_forms() -> None:
    employees = [
        HrEmployee(company_id=1, user_id=2, display_name="Ali Valiyev"),
        HrEmployee(company_id=1, user_id=4, display_name="Alisher"),
    ]
    found = hr.match_assignee("Ali, savdo hisobotini topshir", employees)
    assert found is not None and found[0].user_id == 2 and found[1] == "savdo hisobotini topshir"
    found = hr.match_assignee("Alisherga ombor", employees)
    assert found is not None and found[0].user_id == 4 and found[1] == "ombor"
    assert hr.match_assignee("Bobur, ish", employees) is None


# ---------------------------------------------------------------- tasks


@pytest.mark.asyncio
async def test_task_status_rules(session: AsyncSession) -> None:
    company, boss, ali, nodira = await _team(session)
    ali_emp = await hr.get_employee(session, company.id, ali.id)
    assert ali_emp is not None and ali_emp.display_name == "Ali Valiyev"
    task = await hr.create_task(session, company, boss, ali_emp, "hisobot", None)

    assert await hr.change_task_status(session, nodira, task.id, TASK_ACCEPTED) is None  # not the assignee
    assert await hr.change_task_status(session, boss, task.id, TASK_DONE) is None  # creator cannot finish it
    assert (await hr.change_task_status(session, ali, task.id, TASK_ACCEPTED)) is not None
    assert await hr.change_task_status(session, ali, task.id, TASK_REJECTED) is None  # already accepted
    done = await hr.change_task_status(session, ali, task.id, TASK_DONE)
    assert done is not None and done.done_at is not None
    assert await hr.change_task_status(session, boss, task.id, TASK_CANCELLED) is None  # closed

    other = await hr.create_task(session, company, boss, ali_emp, "boshqa", None)
    assert await hr.change_task_status(session, ali, other.id, TASK_CANCELLED) is None
    assert await hr.change_task_status(session, boss, other.id, TASK_CANCELLED) is not None
    assert await hr.open_tasks_for(session, ali.id) == []


@pytest.mark.asyncio
async def test_task_reminder_two_hours_before_once(session: AsyncSession) -> None:
    company, boss, ali, _ = await _team(session)
    ali_emp = await hr.get_employee(session, company.id, ali.id)
    assert ali_emp is not None
    due = datetime(2026, 12, 8, 18, 0, tzinfo=TASHKENT_TZ)
    await hr.create_task(session, company, boss, ali_emp, "hisobot", due)
    sent: list[tuple[int, str]] = []

    async def send(chat: int, text: str) -> None:
        sent.append((chat, text))

    assert await hr.send_task_reminders(session, send, now=due - timedelta(hours=3)) == 0
    assert await hr.send_task_reminders(session, send, now=due - timedelta(minutes=90)) == 1
    assert await hr.send_task_reminders(session, send, now=due - timedelta(minutes=30)) == 0
    assert sent[0][0] == 2 and "90 daqiqa qoldi" in sent[0][1]


# ---------------------------------------------------------------- attendance


def test_distance() -> None:
    assert 40 < hr.distance_m(*OFFICE, *NEAR) < 70
    assert hr.distance_m(*OFFICE, *FAR) > 1000


@pytest.mark.asyncio
async def test_check_in_geofence_and_lateness(session: AsyncSession) -> None:
    company, _, ali, nodira = await _team(session)

    outside = await hr.check_in(session, company, ali.id, *FAR, now=TUESDAY_0850)
    assert outside.status == "outside" and outside.distance > 1000
    assert (await hr.check_in(session, company, ali.id, *NEAR, now=TUESDAY_0850)).status == "ok"
    assert (await hr.check_in(session, company, ali.id, *NEAR, now=TUESDAY_0850)).status == "already"
    late_time = datetime(2026, 12, 8, 9, 11, tzinfo=TASHKENT_TZ)  # grace is 10 minutes
    assert (await hr.check_in(session, company, nodira.id, *NEAR, now=late_time)).status == "late"

    out = await hr.check_out(session, company, ali.id, *NEAR, now=datetime(2026, 12, 8, 18, 5, tzinfo=TASHKENT_TZ))
    assert out.status == "ok"
    assert (await hr.check_out(session, company, ali.id, *FAR)).status == "outside"


@pytest.mark.asyncio
async def test_check_in_without_office(session: AsyncSession) -> None:
    boss, ali = await _user(session, 1, "R"), await _user(session, 2, "A")
    company = await hr.create_company(session, boss, "X")
    await hr.join_company(session, ali, company.invite_code, "Ali")
    assert (await hr.check_in(session, company, ali.id, *NEAR)).status == "no_office"


@pytest.mark.asyncio
async def test_daily_attendance_report_once_after_start(session: AsyncSession) -> None:
    company, _, ali, _nodira = await _team(session)
    await hr.check_in(session, company, ali.id, *NEAR, now=TUESDAY_0850)
    sent: list[tuple[int, str]] = []

    async def send(chat: int, text: str) -> None:
        sent.append((chat, text))

    assert await hr.send_attendance_reports(session, send, now=datetime(2026, 12, 8, 9, 30, tzinfo=TASHKENT_TZ)) == 0
    report_time = datetime(2026, 12, 8, 10, 5, tzinfo=TASHKENT_TZ)
    assert await hr.send_attendance_reports(session, send, now=report_time) == 1
    assert await hr.send_attendance_reports(session, send, now=report_time + timedelta(minutes=5)) == 0
    chat, text = sent[0]
    assert chat == 1
    assert "Keldi (1): Ali Valiyev 08:50" in text and "Kelmadi (1): Nodira" in text
    sunday = datetime(2026, 12, 13, 10, 5, tzinfo=TASHKENT_TZ)
    assert await hr.send_attendance_reports(session, send, now=sunday) == 0


@pytest.mark.asyncio
async def test_kpi(session: AsyncSession) -> None:
    company, boss, ali, _nodira = await _team(session)
    ali_emp = await hr.get_employee(session, company.id, ali.id)
    assert ali_emp is not None
    future = datetime.now(UTC) + timedelta(days=1)
    past = datetime.now(UTC) - timedelta(hours=1)
    t1 = await hr.create_task(session, company, boss, ali_emp, "a", future)
    await hr.change_task_status(session, ali, t1.id, TASK_DONE)  # on time
    await hr.create_task(session, company, boss, ali_emp, "b", past)  # overdue, open
    await hr.check_in(session, company, ali.id, *NEAR)

    today = datetime.now(TASHKENT_TZ).date()
    rows = await hr.kpi(session, company.id, date(today.year, today.month, 1), today + timedelta(days=1))
    by_name = {r.name: r for r in rows}
    assert set(by_name) == {"Ali Valiyev", "Nodira"}  # the manager is not counted
    ali_kpi = by_name["Ali Valiyev"]
    assert (ali_kpi.tasks, ali_kpi.done, ali_kpi.on_time, ali_kpi.overdue_open, ali_kpi.days_present) == (2, 1, 1, 1, 1)
    assert "1/2 bajarildi, o'z vaqtida 100%" in hr.format_kpi("KPI", rows)


def test_parse_work_start() -> None:
    assert hr.parse_work_start("08:30") == time(8, 30)
    assert hr.parse_work_start("sakkiz") is None

"""Lawyer deadlines (F6.4): parse "Sud majlisi 25.11 soat 10:00", store, remind -3d / -1d / on the day."""

import html
import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.deadline import LawyerDeadline
from app.services.push_service import TASHKENT_TZ

logger = logging.getLogger(__name__)

DEFAULT_TIME = time(9, 0)
DAY_REMINDER_HOUR = 8
MAX_TITLE_LEN = 500

STAGE_3D = "3d"
STAGE_1D = "1d"
STAGE_DAY = "day"

_TIME_RE = re.compile(r"(?:\bsoat\s*)?\b([01]?\d|2[0-3]):([0-5]\d)\b", re.IGNORECASE)
_DATE_RE = re.compile(r"\b(\d{1,2})[./](\d{1,2})(?:[./](\d{4}|\d{2}))?\b")

SendText = Callable[[int, str], Awaitable[object]]


@dataclass(frozen=True)
class ParsedDeadline:
    title: str
    due_at: datetime  # timezone-aware


def parse_deadline(text: str, now: datetime | None = None) -> ParsedDeadline | None:
    """Extract a date (dd.mm[.yyyy]) and optional time (hh:mm) from free text.

    A date without a year that has already passed this year is moved to next year.
    Returns None when no valid date is present.
    """
    now_local = (now or datetime.now(UTC)).astimezone(TASHKENT_TZ)
    rest = text

    due_time = DEFAULT_TIME
    time_match = _TIME_RE.search(rest)
    if time_match:
        due_time = time(int(time_match.group(1)), int(time_match.group(2)))
        rest = rest[: time_match.start()] + " " + rest[time_match.end() :]

    date_match = _DATE_RE.search(rest)
    if not date_match:
        return None
    day, month, year_raw = int(date_match.group(1)), int(date_match.group(2)), date_match.group(3)
    year = now_local.year
    if year_raw:
        year = int(year_raw) + (2000 if len(year_raw) == 2 else 0)
    try:
        due_date = date(year, month, day)
    except ValueError:
        return None
    if not year_raw and due_date < now_local.date():
        try:
            due_date = date(year + 1, month, day)
        except ValueError:  # 29.02 with no leap year next year
            return None
    rest = rest[: date_match.start()] + " " + rest[date_match.end() :]

    title = " ".join(rest.replace(",", " ").split()).strip(" -—:;.") or "Muddat"
    due_at = datetime.combine(due_date, due_time, tzinfo=TASHKENT_TZ)
    return ParsedDeadline(title=title[:MAX_TITLE_LEN], due_at=due_at)


def format_due(due_at: datetime) -> str:
    """dd.mm.yyyy, hh:mm in Tashkent time."""
    return due_at.astimezone(TASHKENT_TZ).strftime("%d.%m.%Y, %H:%M")


def as_aware(value: datetime) -> datetime:
    """SQLite drops tzinfo; stored values are UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def pending_stage(deadline: LawyerDeadline, now: datetime) -> str | None:
    """The reminder stage that is due now, or None."""
    due = as_aware(deadline.due_at)
    if deadline.is_done or now >= due:
        return None
    left = due - now
    now_local, due_local = now.astimezone(TASHKENT_TZ), due.astimezone(TASHKENT_TZ)
    if now_local.date() == due_local.date():
        if not deadline.reminded_day and (now_local.hour >= DAY_REMINDER_HOUR or left <= timedelta(hours=2)):
            return STAGE_DAY
        return None
    if left <= timedelta(days=1):
        return None if deadline.reminded_1d else STAGE_1D
    if left <= timedelta(days=3):
        return None if deadline.reminded_3d else STAGE_3D
    return None


def _mark_stage(deadline: LawyerDeadline, stage: str) -> None:
    """Mark this stage and every earlier one as sent, so a late stage never repeats an early one."""
    deadline.reminded_3d = True
    if stage in (STAGE_1D, STAGE_DAY):
        deadline.reminded_1d = True
    if stage == STAGE_DAY:
        deadline.reminded_day = True


def reminder_text(deadline: LawyerDeadline, stage: str) -> str:
    """Telegram HTML reminder."""
    lead = {STAGE_3D: "3 kun qoldi", STAGE_1D: "Ertaga", STAGE_DAY: "Bugun"}[stage]
    return (
        f"⏰ <b>{lead}:</b> {html.escape(deadline.title)}\n"
        f"🗓 {format_due(as_aware(deadline.due_at))}"
    )


async def create_deadline(session: AsyncSession, owner_telegram_id: int, parsed: ParsedDeadline) -> LawyerDeadline:
    deadline = LawyerDeadline(
        owner_telegram_id=owner_telegram_id,
        title=parsed.title,
        due_at=parsed.due_at.astimezone(UTC),
    )
    session.add(deadline)
    await session.commit()
    await session.refresh(deadline)
    return deadline


async def list_upcoming(
    session: AsyncSession, owner_telegram_id: int, now: datetime | None = None, limit: int = 20
) -> Sequence[LawyerDeadline]:
    """The owner's open deadlines that have not passed yet, soonest first."""
    now = (now or datetime.now(UTC)).astimezone(UTC)
    res = await session.execute(
        select(LawyerDeadline)
        .where(
            LawyerDeadline.owner_telegram_id == owner_telegram_id,
            LawyerDeadline.is_done.is_(False),
            LawyerDeadline.due_at >= now,
        )
        .order_by(LawyerDeadline.due_at)
        .limit(limit)
    )
    return res.scalars().all()


async def get_owned(session: AsyncSession, deadline_id: int, owner_telegram_id: int) -> LawyerDeadline | None:
    res = await session.execute(
        select(LawyerDeadline).where(
            LawyerDeadline.id == deadline_id, LawyerDeadline.owner_telegram_id == owner_telegram_id
        )
    )
    return res.scalar_one_or_none()


async def send_due_reminders(session: AsyncSession, send: SendText, now: datetime | None = None) -> int:
    """Send every reminder that is due. A failed send is retried on the next run."""
    now = (now or datetime.now(UTC)).astimezone(UTC)  # SQLite compares naive UTC
    res = await session.execute(
        select(LawyerDeadline).where(
            LawyerDeadline.is_done.is_(False),
            LawyerDeadline.due_at > now,
            LawyerDeadline.due_at <= now + timedelta(days=3),
        )
    )
    sent = 0
    for deadline in res.scalars().all():
        stage = pending_stage(deadline, now)
        if stage is None:
            continue
        try:
            await send(deadline.owner_telegram_id, reminder_text(deadline, stage))
        except Exception as exc:  # noqa: BLE001 - keep going for other deadlines
            logger.warning("Deadline %d reminder failed: %s", deadline.id, exc)
            continue
        _mark_stage(deadline, stage)
        await session.commit()
        sent += 1
    return sent

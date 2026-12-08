"""Create and update client requests to the lawyer (TZ F5)."""

import re
from collections.abc import Sequence
from datetime import UTC, datetime, time, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.lawyer_request import STATUS_NEW, STATUSES, LawyerRequest

TASHKENT_TZ = timezone(timedelta(hours=5))
_HOURS_RE = re.compile(r"(\d{1,2})[:.](\d{2})\s*[-–—]\s*(\d{1,2})[:.](\d{2})")

Attachment = tuple[str, str]  # (kind, telegram_file_id); kind is "photo" or "document"


def _aware(value: datetime) -> datetime:
    """SQLite returns naive datetimes; treat them as UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def encode_attachments(items: Sequence[Attachment]) -> str:
    return "\n".join(f"{kind}:{file_id}" for kind, file_id in items)


def decode_attachments(raw: str) -> list[Attachment]:
    result: list[Attachment] = []
    for line in raw.splitlines():
        kind, _, file_id = line.partition(":")
        if kind in ("photo", "document") and file_id:
            result.append((kind, file_id))
    return result


def parse_working_hours(text: str) -> tuple[time, time] | None:
    """'09:00 - 18:00' -> (09:00, 18:00); None if the text has no range."""
    match = _HOURS_RE.search(text or "")
    if not match:
        return None
    h1, m1, h2, m2 = (int(g) for g in match.groups())
    if h1 > 23 or h2 > 23 or m1 > 59 or m2 > 59:
        return None
    return time(h1, m1), time(h2, m2)


def is_off_hours(working_hours: str, now: datetime | None = None) -> bool:
    """True outside working hours (Tashkent time) or on Sunday. Unknown format -> False."""
    hours = parse_working_hours(working_hours)
    if not hours:
        return False
    local = (now or datetime.now(UTC)).astimezone(TASHKENT_TZ)
    if local.weekday() == 6:
        return True
    start, end = hours
    return not (start <= local.time() < end)


class LawyerRequestService:
    """Persistence for lawyer requests."""

    @staticmethod
    async def create(
        session: AsyncSession,
        user_id: int,
        region: str,
        summary: str,
        contact_time: str,
        attachments: Sequence[Attachment] = (),
    ) -> LawyerRequest:
        request = LawyerRequest(
            user_id=user_id,
            region=region[:100],
            summary=summary,
            contact_time=contact_time[:100],
            attachments=encode_attachments(attachments),
        )
        session.add(request)
        await session.commit()
        await session.refresh(request)
        return request

    @staticmethod
    async def get(session: AsyncSession, request_id: int) -> LawyerRequest | None:
        return (
            await session.execute(select(LawyerRequest).where(LawyerRequest.id == request_id))
        ).scalar_one_or_none()

    @staticmethod
    async def set_status(
        session: AsyncSession, request: LawyerRequest, status: str, handled_by: str | None
    ) -> LawyerRequest:
        if status not in STATUSES:
            raise ValueError(f"Unknown lawyer request status: {status}")
        now = datetime.now(UTC)
        if request.responded_at is None and status != STATUS_NEW:
            request.responded_at = now
        request.status = status
        request.status_changed_at = now
        request.handled_by = (handled_by or "")[:255] or None
        await session.commit()
        return request

    @staticmethod
    async def set_note(session: AsyncSession, request: LawyerRequest, note: str | None) -> None:
        request.lawyer_note = (note or "").strip() or None
        await session.commit()

    @staticmethod
    async def status_counts(session: AsyncSession) -> dict[str, int]:
        stmt = select(LawyerRequest.status, func.count(LawyerRequest.id)).group_by(
            LawyerRequest.status
        )
        counts = {s: 0 for s in STATUSES}
        for status, count in (await session.execute(stmt)).all():
            counts[str(status)] = int(count)
        return counts

    @staticmethod
    async def avg_response_minutes(session: AsyncSession) -> float | None:
        """Average minutes from creation to the lawyer's first action."""
        rows = (
            await session.execute(
                select(LawyerRequest.created_at, LawyerRequest.responded_at).where(
                    LawyerRequest.responded_at.is_not(None)
                )
            )
        ).all()
        deltas = [
            (_aware(responded) - _aware(created)).total_seconds() / 60
            for created, responded in rows
            if created and responded
        ]
        return round(sum(deltas) / len(deltas), 1) if deltas else None

    @staticmethod
    async def list_recent(
        session: AsyncSession, status: str | None = None, limit: int = 50
    ) -> Sequence[LawyerRequest]:
        stmt = select(LawyerRequest).order_by(LawyerRequest.id.desc()).limit(limit)
        if status:
            stmt = stmt.where(LawyerRequest.status == status)
        return (await session.execute(stmt)).scalars().all()

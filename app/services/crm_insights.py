"""CRM insights in plain language: idle time, next step, lead temperature, "Today" list.

Ideas borrowed from widely used CRMs:
- Pipedrive "rotting": a deal with no activity for N days is flagged.
- Pipedrive activity-based selling: every open lead should have a next step.
- HubSpot lead scoring: a simple hot/warm/cold score with reasons.
- Legal intake CRMs (Clio Grow, Lawmatics): practice area shown on every lead.
"""

from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.chat_message import ChatMessage
from app.db.models.crm import CrmNote, CrmTask
from app.db.models.inquiry import Inquiry

CLOSED_STAGES = {"closed_won", "closed_lost"}
LATE_STAGES = {"proposal_sent", "appointment_booked"}
IDLE_WARN_DAYS = 3
IDLE_ALERT_DAYS = 7
# Uzbekistan has no DST, so a fixed UTC+5 offset is exact and needs no tzdata.
LOCAL_TZ = timezone(timedelta(hours=5), "Asia/Tashkent")


def as_aware(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; treat them as UTC."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def iso_utc(value: datetime | None) -> str | None:
    """ISO string that always carries an offset, so browsers don't read it as local time."""
    aware = as_aware(value)
    return aware.isoformat() if aware else None


def local_day_window(now: datetime) -> tuple[datetime, datetime]:
    """Start and end (exclusive) of the firm's local calendar day containing ``now``, in UTC."""
    local = now.astimezone(LOCAL_TZ)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


async def _max_by_user(session: AsyncSession, model: Any, user_ids: list[int]) -> dict[int, datetime]:
    stmt = (
        select(model.user_id, func.max(model.created_at))
        .where(model.user_id.in_(user_ids))
        .group_by(model.user_id)
    )
    result: dict[int, datetime] = {}
    for uid, ts in (await session.execute(stmt)).all():
        aware = as_aware(ts)
        if aware is not None:
            result[uid] = aware
    return result


async def last_activity_by_user(session: AsyncSession, user_ids: list[int]) -> dict[int, datetime]:
    """Latest moment anything happened with a lead: note, chat message or inquiry."""
    if not user_ids:
        return {}
    merged: dict[int, datetime] = {}
    for model in (CrmNote, ChatMessage, Inquiry):
        for uid, ts in (await _max_by_user(session, model, user_ids)).items():
            if uid not in merged or ts > merged[uid]:
                merged[uid] = ts
    return merged


async def unanswered_chats(session: AsyncSession, now: datetime, limit: int = 30) -> list[dict[str, Any]]:
    """Chats from the last 7 days whose latest message is from the client (nobody replied yet)."""
    from app.db.models.user import User

    latest = (
        select(ChatMessage.user_id, func.max(ChatMessage.id).label("mid"))
        .group_by(ChatMessage.user_id)
        .subquery()
    )
    stmt = (
        select(ChatMessage, User)
        .join(latest, ChatMessage.id == latest.c.mid)
        .join(User, User.id == ChatMessage.user_id)
        .where(
            ChatMessage.sender_type == "user",
            ChatMessage.created_at >= now - timedelta(days=7),
            User.lead_status != "lawyer",
        )
        .order_by(ChatMessage.created_at.asc())
        .limit(limit)
    )
    rows = (await session.execute(stmt)).all()
    return [
        {
            "id": user.id,
            "full_name": user.full_name,
            "platform": msg.channel,
            "instagram_username": user.instagram_username,
            "last_message": (msg.text or f"[{msg.message_type}]")[:140],
            "last_time": (as_aware(msg.created_at) or now).isoformat(),
        }
        for msg, user in rows
    ]


async def next_task_by_user(session: AsyncSession, user_ids: list[int]) -> dict[int, dict[str, Any]]:
    """Earliest open task per lead (tasks without a date come last)."""
    if not user_ids:
        return {}
    stmt = (
        select(CrmTask)
        .where(CrmTask.user_id.in_(user_ids), CrmTask.status == "open")
        .order_by(CrmTask.due_at.is_(None), CrmTask.due_at, CrmTask.id)
    )
    result: dict[int, dict[str, Any]] = {}
    for task in (await session.execute(stmt)).scalars().all():
        if task.user_id is not None and task.user_id not in result:
            due = as_aware(task.due_at)
            result[task.user_id] = {
                "id": task.id,
                "title": task.title,
                "due_at": due.isoformat() if due else None,
                "is_overdue": bool(due and due < datetime.now(UTC)),
            }
    return result


async def practice_area_by_user(session: AsyncSession, user_ids: list[int]) -> dict[int, str]:
    """Legal practice area from the lead's latest categorised inquiry."""
    if not user_ids:
        return {}
    stmt = (
        select(Inquiry.user_id, Inquiry.detected_category)
        .where(Inquiry.user_id.in_(user_ids), Inquiry.detected_category.is_not(None))
        .order_by(Inquiry.created_at.desc())
    )
    result: dict[int, str] = {}
    for uid, category in (await session.execute(stmt)).all():
        if uid not in result and category:
            result[uid] = category
    return result


def lead_temperature(lead: dict[str, Any]) -> tuple[str | None, int, list[str]]:
    """Explainable hot/warm/cold score. Closed leads get no temperature."""
    if lead.get("lead_status") in CLOSED_STAGES:
        return None, 0, []
    score = 0
    reasons: list[str] = []
    idle = lead.get("days_idle")
    if idle is not None and idle <= 1:
        score += 30
        reasons.append("Yaqinda faol bo'lgan")
    elif idle is not None and idle <= 3:
        score += 15
        reasons.append("So'nggi kunlarda faol")
    elif idle is not None and idle >= 14:
        score -= 30
        reasons.append("2 haftadan beri jim")
    if lead.get("priority") == "high":
        score += 20
        reasons.append("Muhim deb belgilangan")
    if lead.get("deal_value"):
        score += 15
        reasons.append("Bitim summasi bor")
    if lead.get("phone_number"):
        score += 10
        reasons.append("Telefon raqami bor")
    if (lead.get("inquiry_count") or 0) >= 2:
        score += 10
        reasons.append("Bir necha marta murojaat qilgan")
    if lead.get("lead_status") in LATE_STAGES:
        score += 15
        reasons.append("Bitimga yaqin bosqichda")
    temperature = "hot" if score >= 50 else "warm" if score >= 25 else "cold"
    return temperature, score, reasons


def enrich_lead(
    lead: dict[str, Any],
    last_activity: datetime | None,
    next_task: dict[str, Any] | None,
    practice_area: str | None,
    now: datetime,
) -> None:
    """Add idle time, health flags, next step and temperature to a board lead (in place)."""
    created = as_aware(datetime.fromisoformat(lead["created_at"])) if lead.get("created_at") else None
    anchor = max(filter(None, [last_activity, created]), default=None)
    days_idle = (now - anchor).days if anchor else None
    is_open = lead.get("lead_status") not in CLOSED_STAGES

    lead["last_activity_at"] = anchor.isoformat() if anchor else None
    lead["days_idle"] = days_idle
    lead["health"] = (
        "ok"
        if not is_open or days_idle is None or days_idle < IDLE_WARN_DAYS
        else "warning" if days_idle < IDLE_ALERT_DAYS else "danger"
    )
    lead["next_task"] = next_task
    lead["needs_next_step"] = is_open and next_task is None and not lead.get("next_follow_up_at")
    lead["practice_area"] = practice_area
    temperature, score, reasons = lead_temperature(lead)
    lead["temperature"] = temperature
    lead["score"] = score
    lead["score_reasons"] = reasons


def build_today(leads: list[dict[str, Any]], tasks: list[dict[str, Any]], now: datetime) -> dict[str, Any]:
    """Group everything that needs attention today into simple, plain-language buckets."""
    _, end_today = local_day_window(now)
    week_ago = now - timedelta(days=7)

    def brief(lead: dict[str, Any]) -> dict[str, Any]:
        keys = (
            "id", "full_name", "phone_number", "platform", "instagram_username", "lead_status",
            "priority", "deal_value", "days_idle", "temperature", "practice_area", "next_follow_up_at",
        )
        return {k: lead.get(k) for k in keys}

    def follow_up_due(lead: dict[str, Any]) -> bool:
        raw = lead.get("next_follow_up_at")
        due = as_aware(datetime.fromisoformat(raw)) if raw else None
        return bool(due and due < end_today and lead.get("lead_status") not in CLOSED_STAGES)

    def is_recent(lead: dict[str, Any]) -> bool:
        created = as_aware(datetime.fromisoformat(lead["created_at"])) if lead.get("created_at") else None
        return bool(created and created >= week_ago)

    open_leads = [lead for lead in leads if lead.get("lead_status") not in CLOSED_STAGES]
    new_leads = [lead for lead in open_leads if lead.get("lead_status") == "new" and is_recent(lead)]
    new_ids = {lead["id"] for lead in new_leads}
    follow_ups = [lead for lead in open_leads if follow_up_due(lead)]
    forgotten = sorted(
        (lead for lead in open_leads if lead.get("health") == "danger" and lead["id"] not in new_ids),
        key=lambda x: -(x.get("days_idle") or 0),
    )
    no_next = [
        lead for lead in open_leads
        if lead.get("needs_next_step") and lead["id"] not in new_ids and lead.get("health") != "danger"
    ]
    hot = [lead for lead in open_leads if lead.get("temperature") == "hot"]

    overdue_tasks = [t for t in tasks if t["status"] == "open" and t["is_overdue"]]
    def due_by_tonight(task: dict[str, Any]) -> bool:
        due = as_aware(datetime.fromisoformat(task["due_at"])) if task.get("due_at") else None
        return bool(due and due < end_today)

    today_tasks = [
        t for t in tasks if t["status"] == "open" and not t["is_overdue"] and due_by_tonight(t)
    ]

    buckets = {
        "overdue_tasks": overdue_tasks[:30],
        "today_tasks": today_tasks[:30],
        "follow_ups": [brief(x) for x in follow_ups[:30]],
        "new_leads": [brief(x) for x in new_leads[:30]],
        "forgotten": [brief(x) for x in forgotten[:30]],
        "no_next_step": [brief(x) for x in no_next[:30]],
        "hot": [brief(x) for x in sorted(hot, key=lambda x: -(x.get("score") or 0))[:10]],
    }
    counts = {
        "overdue_tasks": len(overdue_tasks),
        "today_tasks": len(today_tasks),
        "follow_ups": len(follow_ups),
        "new_leads": len(new_leads),
        "forgotten": len(forgotten),
        "no_next_step": len(no_next),
        "hot": len(hot),
    }
    counts["total_actions"] = (
        counts["overdue_tasks"] + counts["today_tasks"] + counts["follow_ups"]
        + counts["new_leads"] + counts["forgotten"]
    )
    return {"generated_at": now.isoformat(), "counts": counts, **buckets}

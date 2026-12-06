"""Automatic CRM updates triggered by bot events (phone shared, payment confirmed, SOS).

Every hook is best-effort: it never raises, so a CRM hiccup can't break the bot flow.
Hooks only add to the session; the caller commits.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.crm import CrmTask
from app.db.models.user import User
from app.services.crm_service import CrmService

logger = logging.getLogger(__name__)

AUTHOR = "Avtomatik"
CALL_TASK_TITLE = "📞 Mijozga qo'ng'iroq qilish"
SOS_TASK_TITLE = "🚨 Shoshilinch murojaat (SOS)"

# Stages a lead can be auto-promoted out of when it shares a phone number
_PRE_CONTACT_STAGES = {"new", "contacted", "lead_notified"}
# Stages that already mean "sold"; a payment must not move the lead backwards
_SOLD_STAGES = {"closed_won", "service_purchased", "in_progress", "completed"}


async def _ensure_open_task(
    session: AsyncSession, user_id: int, title: str, due_in: timedelta, priority: str
) -> CrmTask | None:
    """Create a task for the lead unless an open one with the same title already exists."""
    existing = await session.execute(
        select(CrmTask.id).where(
            CrmTask.user_id == user_id, CrmTask.title == title, CrmTask.status == "open"
        )
    )
    if existing.first() is not None:
        return None
    profile = await CrmService.get_or_create_profile(session, user_id)
    task = CrmTask(
        user_id=user_id,
        title=title,
        due_at=datetime.now(UTC) + due_in,
        priority=priority,
        assigned_to_id=profile.assigned_to_id,
    )
    session.add(task)
    return task


async def _run_isolated(
    session: AsyncSession, label: str, user_id: int, action: Callable[[], Awaitable[None]]
) -> None:
    """Run a CRM extra inside a SAVEPOINT; on failure undo only its own changes and log."""
    try:
        async with session.begin_nested():
            await action()
    except Exception as e:  # noqa: BLE001
        logger.error("Lead automation (%s) failed for user %s: %s", label, user_id, e)


async def on_phone_captured(session: AsyncSession, user: User) -> None:
    """Lead shared a phone number: mark it verified and remind the team to call.

    The stage promotion is core bot behaviour (it predates the CRM) and is applied outside
    the savepoint on purpose: a broken CRM table must not stop a lead from being verified.
    Only the timeline note and the task are best-effort.
    """

    old_stage = user.lead_status
    if old_stage in _PRE_CONTACT_STAGES:
        user.lead_status = "verified_lead"

    async def action() -> None:
        if user.lead_status != old_stage:
            CrmService.add_note(session, user.id, f"{old_stage} → {user.lead_status}", "stage_change", AUTHOR)
        await _ensure_open_task(session, user.id, CALL_TASK_TITLE, timedelta(hours=1), "high")

    await _run_isolated(session, "phone", user.id, action)


async def on_payment_confirmed(session: AsyncSession, user_id: int, amount: object = None) -> None:
    """Payment confirmed: the deal is won (stage applied even if the CRM note can't be written)."""

    user = await CrmService.get_user(session, user_id)
    if user is None:
        return
    old_stage = user.lead_status
    if old_stage not in _SOLD_STAGES:
        user.lead_status = "closed_won"

    async def action() -> None:
        if user.lead_status != old_stage:
            CrmService.add_note(session, user_id, f"{old_stage} → {user.lead_status}", "stage_change", AUTHOR)
        text = f"💰 To'lov tasdiqlandi: {amount}" if amount is not None else "💰 To'lov tasdiqlandi"
        CrmService.add_note(session, user_id, text, "system", AUTHOR)

    await _run_isolated(session, "payment", user_id, action)


async def on_sos(session: AsyncSession, user: User, question: str = "") -> None:
    """High-risk request: raise the lead's priority and create an urgent task."""

    async def action() -> None:
        profile = await CrmService.get_or_create_profile(session, user.id)
        profile.priority = "high"
        task = await _ensure_open_task(session, user.id, SOS_TASK_TITLE, timedelta(minutes=15), "high")
        if task is not None and question:
            task.description = question[:1000]

    await _run_isolated(session, "SOS", user.id, action)

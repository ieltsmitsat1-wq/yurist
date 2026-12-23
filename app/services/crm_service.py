"""CRM business logic: lead profiles, activity timeline, tasks and analytics."""

import csv
import io
import re
import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.appointment import Appointment
from app.db.models.crm import CrmLeadProfile, CrmNote, CrmTask
from app.db.models.inquiry import Inquiry
from app.db.models.system_access import SystemAccess
from app.db.models.transaction import PAID_STATUSES, Transaction
from app.db.models.user import User
from app.services import crm_insights as insights

PIPELINE_ORDER = [
    "new",
    "verified_lead",
    "express_audit",
    "proposal_sent",
    "appointment_booked",
    "closed_won",
    "closed_lost",
]
WON_STAGES = {"closed_won"}
_NUMERIC_LIKE = re.compile(r"[+\-]?[\d\s().]+")


def _iso(value: datetime | None) -> str | None:
    return insights.iso_utc(value)


def _as_aware(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; treat them as UTC for comparisons."""
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def normalize_tags(raw: str | list[str] | None) -> str:
    """Normalize tags into a de-duplicated, comma separated string."""
    if raw is None:
        return ""
    items = raw.split(",") if isinstance(raw, str) else raw
    seen: list[str] = []
    for item in items:
        tag = item.strip().lower()
        if tag and tag not in seen:
            seen.append(tag)
    return ",".join(seen)


def _escape_like(value: str) -> str:
    """Escape LIKE wildcards so user input is matched literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def split_tags(raw: str | None) -> list[str]:
    return [t for t in (raw or "").split(",") if t]


def generate_manual_telegram_id() -> int:
    """Negative synthetic id outside the Instagram synthetic range (< 2**62)."""
    return -(2**62 + secrets.randbelow(2**61))


def serialize_profile(profile: CrmLeadProfile | None, team: dict[int, str]) -> dict[str, Any]:
    if profile is None:
        return {
            "email": None,
            "company": None,
            "source": None,
            "tags": [],
            "deal_value": None,
            "priority": "normal",
            "assigned_to_id": None,
            "assigned_to_name": None,
            "next_follow_up_at": None,
            "lost_reason": None,
        }
    return {
        "email": profile.email,
        "company": profile.company,
        "source": profile.source,
        "tags": split_tags(profile.tags),
        "deal_value": float(profile.deal_value) if profile.deal_value is not None else None,
        "priority": profile.priority,
        "assigned_to_id": profile.assigned_to_id,
        "assigned_to_name": team.get(profile.assigned_to_id) if profile.assigned_to_id else None,
        "next_follow_up_at": _iso(profile.next_follow_up_at),
        "lost_reason": profile.lost_reason,
    }


def serialize_note(note: CrmNote) -> dict[str, Any]:
    return {
        "id": note.id,
        "user_id": note.user_id,
        "note_type": note.note_type,
        "text": note.text,
        "author": note.author,
        "created_at": _iso(note.created_at),
    }


def serialize_task(task: CrmTask, team: dict[int, str], lead_name: str | None = None) -> dict[str, Any]:
    due = _as_aware(task.due_at)
    return {
        "id": task.id,
        "user_id": task.user_id,
        "lead_name": lead_name,
        "title": task.title,
        "description": task.description,
        "due_at": _iso(task.due_at),
        "priority": task.priority,
        "status": task.status,
        "assigned_to_id": task.assigned_to_id,
        "assigned_to_name": team.get(task.assigned_to_id) if task.assigned_to_id else None,
        "completed_at": _iso(task.completed_at),
        "created_at": _iso(task.created_at),
        "is_overdue": bool(task.status == "open" and due and due < datetime.now(UTC)),
    }


class CrmService:
    """Async CRM operations used by the admin API."""

    @staticmethod
    async def team_map(session: AsyncSession) -> dict[int, str]:
        res = await session.execute(select(SystemAccess.id, SystemAccess.name))
        return {row[0]: row[1] for row in res.all()}

    @staticmethod
    async def get_user(session: AsyncSession, user_id: int) -> User | None:
        res = await session.execute(select(User).where(User.id == user_id))
        return res.scalar_one_or_none()

    @staticmethod
    async def get_or_create_profile(session: AsyncSession, user_id: int) -> CrmLeadProfile:
        res = await session.execute(select(CrmLeadProfile).where(CrmLeadProfile.user_id == user_id))
        profile = res.scalar_one_or_none()
        if profile is None:
            profile = CrmLeadProfile(user_id=user_id)
            session.add(profile)
            await session.flush()
        return profile

    @staticmethod
    def add_note(
        session: AsyncSession, user_id: int, text: str, note_type: str = "note", author: str | None = None
    ) -> CrmNote:
        note = CrmNote(user_id=user_id, text=text, note_type=note_type, author=author)
        session.add(note)
        return note

    @classmethod
    async def change_stage(
        cls, session: AsyncSession, user: User, new_stage: str, author: str | None = None
    ) -> bool:
        """Move a lead to another pipeline stage and log it. Returns True if changed."""
        old_stage = user.lead_status
        if old_stage == new_stage:
            return False
        user.lead_status = new_stage
        cls.add_note(session, user.id, f"{old_stage} → {new_stage}", "stage_change", author)
        return True

    @classmethod
    async def list_board(
        cls,
        session: AsyncSession,
        search: str | None = None,
        platform: str | None = None,
        assigned_to_id: int | None = None,
        tag: str | None = None,
        priority: str | None = None,
        limit: int = 500,
    ) -> list[dict[str, Any]]:
        """Return enriched leads for pipeline board, table and export."""
        stmt = (
            select(User, CrmLeadProfile)
            .outerjoin(CrmLeadProfile, CrmLeadProfile.user_id == User.id)
            .order_by(User.created_at.desc())
            .limit(limit)
        )
        if search:
            like = f"%{_escape_like(search.strip())}%"
            stmt = stmt.where(
                or_(
                    User.full_name.ilike(like, escape="\\"),
                    User.phone_number.ilike(like, escape="\\"),
                    User.instagram_username.ilike(like, escape="\\"),
                    CrmLeadProfile.email.ilike(like, escape="\\"),
                    CrmLeadProfile.company.ilike(like, escape="\\"),
                )
            )
        if platform:
            stmt = stmt.where(User.platform == platform)
        if assigned_to_id is not None:
            stmt = stmt.where(CrmLeadProfile.assigned_to_id == assigned_to_id)
        if priority:
            stmt = stmt.where(CrmLeadProfile.priority == priority)
        if tag and tag.strip():
            # Tags are stored as "a,b,c": wrap in commas so only whole tags match
            wrapped = literal(",").concat(CrmLeadProfile.tags).concat(",")
            stmt = stmt.where(wrapped.like(f"%,{_escape_like(tag.strip().lower())},%", escape="\\"))

        rows = (await session.execute(stmt)).all()
        user_ids = [u.id for u, _ in rows]
        team = await cls.team_map(session)
        inquiry_counts = await cls._count_by_user(session, Inquiry.user_id, user_ids)
        open_tasks = await cls._count_by_user(
            session, CrmTask.user_id, user_ids, CrmTask.status == "open"
        )
        paid = await cls._paid_by_user(session, user_ids)
        activity = await insights.last_activity_by_user(session, user_ids)
        next_tasks = await insights.next_task_by_user(session, user_ids)
        areas = await insights.practice_area_by_user(session, user_ids)
        now = datetime.now(UTC)

        leads = [
            {
                "id": u.id,
                "telegram_id": u.telegram_id,
                "full_name": u.full_name,
                "phone_number": u.phone_number,
                "language": u.language,
                "platform": u.platform,
                "instagram_username": u.instagram_username,
                "lead_status": u.lead_status,
                "free_questions_left": u.free_questions_left,
                "is_subscribed": u.is_subscribed,
                "created_at": _iso(u.created_at),
                "inquiry_count": inquiry_counts.get(u.id, 0),
                "open_tasks": open_tasks.get(u.id, 0),
                "total_paid": paid.get(u.id, 0.0),
                **serialize_profile(p, team),
            }
            for u, p in rows
        ]
        for lead in leads:
            lid = lead["id"]
            insights.enrich_lead(lead, activity.get(lid), next_tasks.get(lid), areas.get(lid), now)
        return leads

    @classmethod
    async def today(cls, session: AsyncSession) -> dict[str, Any]:
        """Everything that needs attention today, grouped in plain-language buckets."""
        leads = await cls.list_board(session, limit=2000)
        tasks = await cls.list_tasks(session, task_status="open", limit=1000)
        now = datetime.now(UTC)
        result = insights.build_today(leads, tasks, now)
        unanswered = await insights.unanswered_chats(session, now)
        result["unanswered"] = unanswered
        result["counts"]["unanswered"] = len(unanswered)
        result["counts"]["total_actions"] += len(unanswered)

        from app.api.v1.matters import list_matters_data

        deadlines = await list_matters_data(session, "open", days_ahead=7)
        result["deadlines"] = deadlines
        result["counts"]["deadlines"] = len(deadlines)
        result["counts"]["total_actions"] += len(deadlines)
        return result

    @staticmethod
    async def _count_by_user(
        session: AsyncSession, column: Any, user_ids: list[int], *conditions: Any
    ) -> dict[int, int]:
        if not user_ids:
            return {}
        stmt = select(column, func.count()).where(column.in_(user_ids), *conditions).group_by(column)
        return {row[0]: int(row[1]) for row in (await session.execute(stmt)).all()}

    @staticmethod
    async def _paid_by_user(session: AsyncSession, user_ids: list[int]) -> dict[int, float]:
        if not user_ids:
            return {}
        stmt = (
            select(Transaction.user_id, func.sum(Transaction.amount))
            .where(Transaction.user_id.in_(user_ids), Transaction.payment_status.in_(PAID_STATUSES))
            .group_by(Transaction.user_id)
        )
        return {row[0]: float(row[1] or 0) for row in (await session.execute(stmt)).all()}

    @classmethod
    async def lead_card(cls, session: AsyncSession, user: User) -> dict[str, Any]:
        """Full 360° lead card: profile, timeline, tasks, inquiries, payments, appointments."""
        team = await cls.team_map(session)
        prof_res = await session.execute(select(CrmLeadProfile).where(CrmLeadProfile.user_id == user.id))
        profile = prof_res.scalar_one_or_none()

        notes = (
            await session.execute(
                select(CrmNote).where(CrmNote.user_id == user.id).order_by(CrmNote.created_at.desc(), CrmNote.id.desc())
            )
        ).scalars().all()
        tasks = (
            await session.execute(
                select(CrmTask).where(CrmTask.user_id == user.id).order_by(CrmTask.status, CrmTask.due_at)
            )
        ).scalars().all()
        inquiries = (
            await session.execute(
                select(Inquiry).where(Inquiry.user_id == user.id).order_by(Inquiry.created_at.desc()).limit(20)
            )
        ).scalars().all()
        txs = (
            await session.execute(
                select(Transaction).where(Transaction.user_id == user.id).order_by(Transaction.created_at.desc())
            )
        ).scalars().all()
        appts = (
            await session.execute(
                select(Appointment).where(Appointment.user_id == user.id).order_by(Appointment.scheduled_at.desc())
            )
        ).scalars().all()
        referral_count = (
            await session.execute(select(func.count(User.id)).where(User.referred_by_id == user.id))
        ).scalar() or 0

        total_paid = sum((t.amount for t in txs if t.payment_status in PAID_STATUSES), Decimal(0))
        profile_data = serialize_profile(profile, team)
        summary: dict[str, Any] = {
            "lead_status": user.lead_status,
            "created_at": _iso(user.created_at),
            "phone_number": user.phone_number,
            "inquiry_count": len(inquiries),
            **profile_data,
        }
        insights.enrich_lead(
            summary,
            (await insights.last_activity_by_user(session, [user.id])).get(user.id),
            (await insights.next_task_by_user(session, [user.id])).get(user.id),
            (await insights.practice_area_by_user(session, [user.id])).get(user.id),
            datetime.now(UTC),
        )
        insight_keys = (
            "last_activity_at", "days_idle", "health", "next_task", "needs_next_step",
            "practice_area", "temperature", "score", "score_reasons",
        )
        return {
            "insights": {k: summary[k] for k in insight_keys},
            "id": user.id,
            "telegram_id": user.telegram_id,
            "full_name": user.full_name,
            "phone_number": user.phone_number,
            "language": user.language,
            "platform": user.platform,
            "instagram_username": user.instagram_username,
            "lead_status": user.lead_status,
            "free_questions_left": user.free_questions_left,
            "is_subscribed": user.is_subscribed,
            "referral_code": user.referral_code,
            "referral_count": referral_count,
            "created_at": _iso(user.created_at),
            "total_paid": float(total_paid),
            "profile": profile_data,
            "notes": [serialize_note(n) for n in notes],
            "tasks": [serialize_task(t, team, user.full_name) for t in tasks],
            "inquiries": [
                {
                    "id": i.id,
                    "question_text": i.question_text,
                    "risk_level": i.risk_level,
                    "status": i.status,
                    "channel": i.channel,
                    "detected_category": i.detected_category,
                    "created_at": _iso(i.created_at),
                }
                for i in inquiries
            ],
            "transactions": [
                {
                    "id": t.id,
                    "amount": float(t.amount),
                    "payment_method": t.payment_method,
                    "payment_status": t.payment_status,
                    "created_at": _iso(t.created_at),
                }
                for t in txs
            ],
            "appointments": [
                {
                    "id": a.id,
                    "appointment_type": a.appointment_type,
                    "scheduled_at": _iso(a.scheduled_at),
                    "status": a.status,
                }
                for a in appts
            ],
        }

    @classmethod
    async def list_tasks(
        cls,
        session: AsyncSession,
        task_status: str | None = None,
        due: str | None = None,
        assigned_to_id: int | None = None,
        user_id: int | None = None,
        limit: int = 300,
    ) -> list[dict[str, Any]]:
        stmt = (
            select(CrmTask, User.full_name)
            .outerjoin(User, User.id == CrmTask.user_id)
            .order_by(CrmTask.status, CrmTask.due_at.is_(None), CrmTask.due_at, CrmTask.id.desc())
            .limit(limit)
        )
        if task_status:
            stmt = stmt.where(CrmTask.status == task_status)
        if assigned_to_id is not None:
            stmt = stmt.where(CrmTask.assigned_to_id == assigned_to_id)
        if user_id is not None:
            stmt = stmt.where(CrmTask.user_id == user_id)

        now = datetime.now(UTC)
        start_today, end_today = insights.local_day_window(now)
        if due == "overdue":
            stmt = stmt.where(CrmTask.status == "open", CrmTask.due_at < now)
        elif due == "today":
            stmt = stmt.where(CrmTask.due_at >= start_today, CrmTask.due_at < end_today)
        elif due == "upcoming":
            stmt = stmt.where(CrmTask.due_at >= end_today)

        team = await cls.team_map(session)
        rows = (await session.execute(stmt)).all()
        return [serialize_task(task, team, name) for task, name in rows]

    @staticmethod
    async def analytics(session: AsyncSession, days: int = 30) -> dict[str, Any]:
        """Sales funnel, conversion, deal value, sources, team load and task health."""
        since = datetime.now(UTC) - timedelta(days=days)

        stage_rows = (
            await session.execute(select(User.lead_status, func.count(User.id)).group_by(User.lead_status))
        ).all()
        stages = {row[0]: int(row[1]) for row in stage_rows}
        total_leads = sum(stages.values())
        won = sum(v for k, v in stages.items() if k in WON_STAGES)
        lost = stages.get("closed_lost", 0)

        value_rows = (
            await session.execute(
                select(User.lead_status, func.sum(CrmLeadProfile.deal_value))
                .join(CrmLeadProfile, CrmLeadProfile.user_id == User.id)
                .group_by(User.lead_status)
            )
        ).all()
        stage_value = {row[0]: float(row[1] or 0) for row in value_rows}
        open_pipeline_value = sum(
            v for k, v in stage_value.items() if k not in WON_STAGES and k != "closed_lost"
        )

        source_rows = (
            await session.execute(
                select(func.coalesce(CrmLeadProfile.source, User.platform), func.count(User.id))
                .outerjoin(CrmLeadProfile, CrmLeadProfile.user_id == User.id)
                .group_by(func.coalesce(CrmLeadProfile.source, User.platform))
            )
        ).all()

        new_leads_period = (
            await session.execute(select(func.count(User.id)).where(User.created_at >= since))
        ).scalar() or 0
        revenue_period = (
            await session.execute(
                select(func.sum(Transaction.amount)).where(
                    Transaction.payment_status.in_(PAID_STATUSES), Transaction.created_at >= since
                )
            )
        ).scalar() or 0
        paying_clients = (
            await session.execute(
                select(func.count(func.distinct(Transaction.user_id))).where(
                    Transaction.payment_status.in_(PAID_STATUSES)
                )
            )
        ).scalar() or 0
        total_revenue = (
            await session.execute(
                select(func.sum(Transaction.amount)).where(Transaction.payment_status.in_(PAID_STATUSES))
            )
        ).scalar() or 0

        now = datetime.now(UTC)
        open_tasks = (
            await session.execute(select(func.count(CrmTask.id)).where(CrmTask.status == "open"))
        ).scalar() or 0
        overdue_tasks = (
            await session.execute(
                select(func.count(CrmTask.id)).where(CrmTask.status == "open", CrmTask.due_at < now)
            )
        ).scalar() or 0
        done_period = (
            await session.execute(
                select(func.count(CrmTask.id)).where(CrmTask.status == "done", CrmTask.completed_at >= since)
            )
        ).scalar() or 0

        team_rows = (
            await session.execute(
                select(SystemAccess.id, SystemAccess.name, func.count(CrmLeadProfile.id))
                .outerjoin(CrmLeadProfile, CrmLeadProfile.assigned_to_id == SystemAccess.id)
                .where(SystemAccess.role.in_(["lawyer", "admin"]))
                .group_by(SystemAccess.id, SystemAccess.name)
            )
        ).all()

        return {
            "period_days": days,
            "total_leads": total_leads,
            "new_leads_period": int(new_leads_period),
            "won": won,
            "lost": lost,
            "conversion_rate": round(won / total_leads * 100, 1) if total_leads else 0.0,
            "win_rate": round(won / (won + lost) * 100, 1) if (won + lost) else 0.0,
            "open_pipeline_value": open_pipeline_value,
            "revenue_period": float(revenue_period),
            "total_revenue": float(total_revenue),
            "paying_clients": int(paying_clients),
            "avg_revenue_per_client": round(float(total_revenue) / paying_clients, 2) if paying_clients else 0.0,
            "funnel": [
                {"stage": s, "count": stages.get(s, 0), "value": stage_value.get(s, 0.0)}
                for s in PIPELINE_ORDER
            ],
            "other_stages": [
                {"stage": k, "count": v} for k, v in stages.items() if k not in PIPELINE_ORDER
            ],
            "sources": [{"source": row[0] or "unknown", "count": int(row[1])} for row in source_rows],
            "tasks": {"open": int(open_tasks), "overdue": int(overdue_tasks), "done_period": int(done_period)},
            "team": [{"id": r[0], "name": r[1], "leads": int(r[2])} for r in team_rows],
        }

    @staticmethod
    def leads_to_csv(leads: list[dict[str, Any]]) -> str:
        columns = [
            "id", "full_name", "phone_number", "email", "company", "platform", "instagram_username",
            "language", "lead_status", "priority", "source", "tags", "deal_value", "total_paid",
            "assigned_to_name", "next_follow_up_at", "inquiry_count", "open_tasks", "created_at",
            "practice_area", "temperature", "days_idle", "last_activity_at",
        ]
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(columns)
        for lead in leads:
            row = []
            for col in columns:
                val = lead.get(col)
                if isinstance(val, list):
                    val = ", ".join(val)
                text = "" if val is None else str(val)
                # Neutralize spreadsheet formula injection
                if text[:1] in ("=", "+", "-", "@", "\t", "\r") and not _NUMERIC_LIKE.fullmatch(text):
                    text = "'" + text
                row.append(text)
            writer.writerow(row)
        return "﻿" + buf.getvalue()

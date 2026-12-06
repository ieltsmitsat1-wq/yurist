"""Full CRM endpoints: pipeline board, 360° lead card, notes, tasks, analytics, export.

Mounted under the same ``/crm`` prefix as the legacy CRM router; every path here
is new, so existing endpoints keep working unchanged.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import verify_session_token
from app.db.models.crm import CrmNote, CrmTask
from app.db.models.user import User
from app.db.session import get_db_session
from app.services.crm_service import (
    PIPELINE_ORDER,
    CrmService,
    generate_manual_telegram_id,
    normalize_tags,
    serialize_note,
    serialize_task,
)

router = APIRouter(prefix="/crm", tags=["crm"])

SessionDep = Annotated[AsyncSession, Depends(get_db_session)]
Priority = Literal["low", "normal", "high"]
NoteType = Literal["note", "call", "meeting", "email"]
PROTECTED_NOTE_TYPES = {"stage_change", "system"}


def _check_stage(value: str) -> str:
    if value not in PIPELINE_ORDER:
        raise ValueError(f"Noto'g'ri bosqich. Ruxsat etilgan: {', '.join(PIPELINE_ORDER)}")
    return value


Stage = Annotated[str, AfterValidator(_check_stage)]


def get_actor(
    x_admin_key: Annotated[str | None, Header()] = None,
    authorization: Annotated[str | None, Header()] = None,
) -> str:
    """Best-effort name of the admin performing the action (for the activity log)."""
    token = x_admin_key or (authorization or "").removeprefix("Bearer ").strip()
    return (verify_session_token(token) if token else None) or "admin"


ActorDep = Annotated[str, Depends(get_actor)]


class LeadCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=255)
    phone_number: str | None = Field(default=None, max_length=50)
    language: Literal["uz", "ru"] = "uz"
    lead_status: Stage = "new"
    email: str | None = Field(default=None, max_length=255)
    company: str | None = Field(default=None, max_length=255)
    source: str | None = Field(default=None, max_length=100)
    tags: list[str] | str | None = None
    deal_value: Decimal | None = Field(default=None, ge=0)
    priority: Priority = "normal"
    assigned_to_id: int | None = None
    note: str | None = None


class CrmProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=255)
    phone_number: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=255)
    company: str | None = Field(default=None, max_length=255)
    source: str | None = Field(default=None, max_length=100)
    tags: list[str] | str | None = None
    deal_value: Decimal | None = Field(default=None, ge=0)
    priority: Priority | None = None
    assigned_to_id: int | None = None
    next_follow_up_at: datetime | None = None
    lost_reason: str | None = None
    clear_fields: list[str] = Field(default_factory=list)


class StageUpdate(BaseModel):
    lead_status: Stage
    lost_reason: str | None = None


class BulkStageUpdate(BaseModel):
    user_ids: list[int] = Field(min_length=1, max_length=500)
    lead_status: Stage


class NoteCreate(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    note_type: NoteType = "note"


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: str | None = None
    user_id: int | None = None
    due_at: datetime | None = None
    priority: Priority = "normal"
    assigned_to_id: int | None = None


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = None
    due_at: datetime | None = None
    priority: Priority | None = None
    status: Literal["open", "done"] | None = None
    assigned_to_id: int | None = None
    clear_fields: list[str] = Field(default_factory=list)


async def _require_user(session: AsyncSession, user_id: int) -> User:
    user = await CrmService.get_user(session, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead topilmadi")
    return user


async def _check_assignee(session: AsyncSession, assigned_to_id: int | None) -> None:
    if assigned_to_id is not None and assigned_to_id not in await CrmService.team_map(session):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mas'ul xodim topilmadi")


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    return value.strip() or None


# --- Leads / pipeline ---------------------------------------------------------


@router.get("/board")
async def crm_board(
    session: SessionDep,
    search: str | None = None,
    platform: str | None = None,
    assigned_to_id: int | None = None,
    tag: str | None = None,
    priority: str | None = None,
    limit: Annotated[int, Query(ge=1, le=2000)] = 500,
) -> list[dict[str, Any]]:
    """Enriched leads (profile, tasks, payments) for Kanban board and smart table."""
    return await CrmService.list_board(session, search, platform, assigned_to_id, tag, priority, limit)


@router.get("/today")
async def crm_today(session: SessionDep) -> dict[str, Any]:
    """'Bugun' screen: overdue/today tasks, due follow-ups, new, forgotten and hot leads."""
    return await CrmService.today(session)


@router.get("/export.csv")
async def export_leads_csv(
    session: SessionDep,
    search: str | None = None,
    platform: str | None = None,
    assigned_to_id: int | None = None,
    tag: str | None = None,
    priority: str | None = None,
) -> Response:
    """Export filtered leads as a UTF-8 CSV (Excel friendly)."""
    leads = await CrmService.list_board(session, search, platform, assigned_to_id, tag, priority, 10000)
    filename = f"leads_{datetime.now(UTC):%Y%m%d_%H%M}.csv"
    return Response(
        content=CrmService.leads_to_csv(leads),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/leads", status_code=status.HTTP_201_CREATED)
async def create_lead(payload: LeadCreate, session: SessionDep, actor: ActorDep) -> dict[str, Any]:
    """Create a lead manually (phone call, walk-in, referral from partner...)."""
    await _check_assignee(session, payload.assigned_to_id)
    user = User(
        telegram_id=generate_manual_telegram_id(),
        full_name=payload.full_name.strip(),
        phone_number=_clean(payload.phone_number),
        language=payload.language,
        lead_status=payload.lead_status,
        platform="manual",
    )
    session.add(user)
    await session.flush()

    profile = await CrmService.get_or_create_profile(session, user.id)
    profile.email = _clean(payload.email)
    profile.company = _clean(payload.company)
    profile.source = _clean(payload.source) or "manual"
    profile.tags = normalize_tags(payload.tags)
    profile.deal_value = payload.deal_value
    profile.priority = payload.priority
    profile.assigned_to_id = payload.assigned_to_id
    profile.updated_at = datetime.now(UTC)

    CrmService.add_note(session, user.id, "Lead qo'lda yaratildi", "system", actor)
    if payload.note and payload.note.strip():
        CrmService.add_note(session, user.id, payload.note.strip(), "note", actor)
    await session.commit()
    return {"ok": True, "id": user.id}


@router.get("/leads/{user_id}/card")
async def lead_card(user_id: int, session: SessionDep) -> dict[str, Any]:
    """360° lead card with timeline, tasks, inquiries, payments and appointments."""
    user = await _require_user(session, user_id)
    return await CrmService.lead_card(session, user)


@router.put("/leads/{user_id}/crm-profile")
async def update_crm_profile(
    user_id: int, payload: CrmProfileUpdate, session: SessionDep, actor: ActorDep
) -> dict[str, Any]:
    """Update CRM attributes (contact info, tags, deal value, owner, follow-up date)."""
    user = await _require_user(session, user_id)
    profile = await CrmService.get_or_create_profile(session, user.id)
    data = payload.model_dump(exclude_unset=True, exclude={"clear_fields"})

    if "full_name" in data:
        user.full_name = _clean(payload.full_name)
    if "phone_number" in data:
        user.phone_number = _clean(payload.phone_number)
    for field in ("email", "company", "source", "lost_reason"):
        if field in data:
            setattr(profile, field, _clean(data[field]))
    if "tags" in data:
        profile.tags = normalize_tags(payload.tags)
    if "deal_value" in data:
        profile.deal_value = payload.deal_value
    if payload.priority is not None:
        profile.priority = payload.priority
    if "assigned_to_id" in data:
        await _check_assignee(session, payload.assigned_to_id)
        old_owner = profile.assigned_to_id
        profile.assigned_to_id = payload.assigned_to_id
        if old_owner != payload.assigned_to_id:
            team = await CrmService.team_map(session)
            name = team.get(payload.assigned_to_id or 0, "—")
            CrmService.add_note(session, user.id, f"Mas'ul: {name}", "system", actor)
    if "next_follow_up_at" in data:
        profile.next_follow_up_at = payload.next_follow_up_at

    nullable = {"email", "company", "source", "deal_value", "assigned_to_id", "next_follow_up_at", "lost_reason"}
    for field in payload.clear_fields:
        if field in nullable:
            setattr(profile, field, None)

    profile.updated_at = datetime.now(UTC)
    await session.commit()
    return await CrmService.lead_card(session, user)


@router.put("/leads/{user_id}/stage")
async def move_lead_stage(
    user_id: int, payload: StageUpdate, session: SessionDep, actor: ActorDep
) -> dict[str, Any]:
    """Move a lead across the pipeline and record the change in its timeline."""
    user = await _require_user(session, user_id)
    changed = await CrmService.change_stage(session, user, payload.lead_status, actor)
    if payload.lost_reason and payload.lost_reason.strip():
        profile = await CrmService.get_or_create_profile(session, user.id)
        profile.lost_reason = payload.lost_reason.strip()
        profile.updated_at = datetime.now(UTC)
    await session.commit()
    return {"ok": True, "id": user.id, "lead_status": user.lead_status, "changed": changed}


@router.post("/leads/bulk-stage")
async def bulk_move_stage(payload: BulkStageUpdate, session: SessionDep, actor: ActorDep) -> dict[str, Any]:
    """Move many leads to one stage at once."""
    res = await session.execute(select(User).where(User.id.in_(payload.user_ids)))
    updated = 0
    for user in res.scalars().all():
        if await CrmService.change_stage(session, user, payload.lead_status, actor):
            updated += 1
    await session.commit()
    return {"ok": True, "updated": updated}


# --- Notes / activity timeline --------------------------------------------------


@router.get("/leads/{user_id}/notes")
async def list_notes(user_id: int, session: SessionDep) -> list[dict[str, Any]]:
    await _require_user(session, user_id)
    res = await session.execute(
        select(CrmNote).where(CrmNote.user_id == user_id).order_by(CrmNote.created_at.desc(), CrmNote.id.desc())
    )
    return [serialize_note(n) for n in res.scalars().all()]


@router.post("/leads/{user_id}/notes", status_code=status.HTTP_201_CREATED)
async def add_note(user_id: int, payload: NoteCreate, session: SessionDep, actor: ActorDep) -> dict[str, Any]:
    await _require_user(session, user_id)
    note = CrmService.add_note(session, user_id, payload.text.strip(), payload.note_type, actor)
    await session.commit()
    await session.refresh(note)
    return serialize_note(note)


@router.delete("/notes/{note_id}")
async def delete_note(note_id: int, session: SessionDep) -> dict[str, bool]:
    note = await session.get(CrmNote, note_id)
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Izoh topilmadi")
    if note.note_type in PROTECTED_NOTE_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Avtomatik yozuvlarni (bosqich o'zgarishi, tizim) o'chirib bo'lmaydi",
        )
    await session.delete(note)
    await session.commit()
    return {"ok": True}


# --- Tasks ---------------------------------------------------------------------


@router.get("/tasks")
async def list_tasks(
    session: SessionDep,
    task_status: Literal["open", "done"] | None = None,
    due: Literal["overdue", "today", "upcoming"] | None = None,
    assigned_to_id: int | None = None,
    user_id: int | None = None,
) -> list[dict[str, Any]]:
    return await CrmService.list_tasks(session, task_status, due, assigned_to_id, user_id)


@router.post("/tasks", status_code=status.HTTP_201_CREATED)
async def create_task(payload: TaskCreate, session: SessionDep, actor: ActorDep) -> dict[str, Any]:
    await _check_assignee(session, payload.assigned_to_id)
    lead_name: str | None = None
    if payload.user_id is not None:
        lead_name = (await _require_user(session, payload.user_id)).full_name
    task = CrmTask(**payload.model_dump())
    session.add(task)
    if payload.user_id is not None:
        CrmService.add_note(session, payload.user_id, f"Vazifa: {payload.title}", "system", actor)
    await session.commit()
    await session.refresh(task)
    return serialize_task(task, await CrmService.team_map(session), lead_name)


@router.put("/tasks/{task_id}")
async def update_task(task_id: int, payload: TaskUpdate, session: SessionDep, actor: ActorDep) -> dict[str, Any]:
    task = await session.get(CrmTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vazifa topilmadi")
    await _check_assignee(session, payload.assigned_to_id)
    data = payload.model_dump(exclude_unset=True, exclude={"clear_fields", "status"})
    for field, value in data.items():
        if value is not None:
            setattr(task, field, value)
    for field in payload.clear_fields:
        if field in {"description", "due_at", "assigned_to_id"}:
            setattr(task, field, None)
    if payload.status and payload.status != task.status:
        task.status = payload.status
        task.completed_at = datetime.now(UTC) if payload.status == "done" else None
        if payload.status == "done" and task.user_id is not None:
            CrmService.add_note(session, task.user_id, f"Bajarildi: {task.title}", "system", actor)
    await session.commit()
    await session.refresh(task)
    lead_name = None
    if task.user_id is not None:
        lead = await CrmService.get_user(session, task.user_id)
        lead_name = lead.full_name if lead else None
    return serialize_task(task, await CrmService.team_map(session), lead_name)


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: int, session: SessionDep) -> dict[str, bool]:
    task = await session.get(CrmTask, task_id)
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Vazifa topilmadi")
    await session.delete(task)
    await session.commit()
    return {"ok": True}


# --- Analytics -------------------------------------------------------------------


@router.get("/analytics")
async def crm_analytics(
    session: SessionDep, days: Annotated[int, Query(ge=1, le=365)] = 30
) -> dict[str, Any]:
    """Sales funnel, conversion & win rate, pipeline value, sources, team load, task health."""
    return await CrmService.analytics(session, days)

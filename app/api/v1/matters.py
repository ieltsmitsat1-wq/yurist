"""Legal cases (ishlar) with court dates / deadlines, linked to CRM leads."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.crm import CrmMatter
from app.db.models.user import User
from app.db.session import get_db_session
from app.services.crm_service import CrmService

router = APIRouter(prefix="/crm/matters", tags=["crm"])
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


class MatterIn(BaseModel):
    user_id: int
    title: str = Field(min_length=1, max_length=255)
    case_number: str | None = None
    court: str | None = None
    status: Literal["open", "closed"] = "open"
    next_date: datetime | None = None
    next_date_label: str | None = None
    notes: str | None = None
    assigned_to_id: int | None = None


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def serialize_matter(m: CrmMatter, lead_name: str | None, team: dict[int, str]) -> dict[str, Any]:
    due = _aware(m.next_date)
    now = datetime.now(UTC)
    return {
        "id": m.id,
        "user_id": m.user_id,
        "lead_name": lead_name,
        "title": m.title,
        "case_number": m.case_number,
        "court": m.court,
        "status": m.status,
        "next_date": due.isoformat() if due else None,
        "next_date_label": m.next_date_label,
        "notes": m.notes,
        "assigned_to_id": m.assigned_to_id,
        "assigned_to_name": team.get(m.assigned_to_id) if m.assigned_to_id else None,
        "is_overdue": bool(m.status == "open" and due and due < now),
        "is_soon": bool(m.status == "open" and due and now <= due <= now + timedelta(days=7)),
    }


async def list_matters_data(
    session: AsyncSession, matter_status: str | None = None, user_id: int | None = None, days_ahead: int | None = None
) -> list[dict[str, Any]]:
    """Matters ordered by nearest date first (undated last)."""
    stmt = select(CrmMatter, User.full_name).join(User, User.id == CrmMatter.user_id)
    if matter_status:
        stmt = stmt.where(CrmMatter.status == matter_status)
    if user_id is not None:
        stmt = stmt.where(CrmMatter.user_id == user_id)
    if days_ahead is not None:
        stmt = stmt.where(
            CrmMatter.next_date.is_not(None),
            CrmMatter.next_date <= datetime.now(UTC) + timedelta(days=days_ahead),
        )
    rows = (await session.execute(stmt)).all()
    team = await CrmService.team_map(session)
    items = [serialize_matter(m, name, team) for m, name in rows]
    items.sort(key=lambda x: (x["next_date"] is None, x["next_date"] or ""))
    return items


async def _check_refs(session: AsyncSession, payload: MatterIn) -> None:
    if await CrmService.get_user(session, payload.user_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Mijoz topilmadi")
    if payload.assigned_to_id is not None and payload.assigned_to_id not in await CrmService.team_map(session):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Mas'ul topilmadi")


@router.get("")
async def list_matters(
    session: SessionDep,
    matter_status: Annotated[str | None, Query(alias="status")] = None,
    user_id: int | None = None,
) -> list[dict[str, Any]]:
    return await list_matters_data(session, matter_status, user_id)


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_matter(payload: MatterIn, session: SessionDep) -> dict[str, Any]:
    await _check_refs(session, payload)
    matter = CrmMatter(**payload.model_dump())
    session.add(matter)
    CrmService.add_note(session, payload.user_id, f"⚖️ Yangi ish ochildi: {payload.title}", "system")
    await session.commit()
    await session.refresh(matter)
    user = await CrmService.get_user(session, matter.user_id)
    return serialize_matter(matter, user.full_name if user else None, await CrmService.team_map(session))


async def _get(session: AsyncSession, matter_id: int) -> CrmMatter:
    matter = (await session.execute(select(CrmMatter).where(CrmMatter.id == matter_id))).scalar_one_or_none()
    if matter is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ish topilmadi")
    return matter


@router.put("/{matter_id}")
async def update_matter(matter_id: int, payload: MatterIn, session: SessionDep) -> dict[str, Any]:
    matter = await _get(session, matter_id)
    await _check_refs(session, payload)
    for key, value in payload.model_dump().items():
        setattr(matter, key, value)
    await session.commit()
    await session.refresh(matter)
    user = await CrmService.get_user(session, matter.user_id)
    return serialize_matter(matter, user.full_name if user else None, await CrmService.team_map(session))


@router.delete("/{matter_id}")
async def delete_matter(matter_id: int, session: SessionDep) -> dict[str, bool]:
    await session.delete(await _get(session, matter_id))
    await session.commit()
    return {"ok": True}

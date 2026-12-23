"""Inbox quick-reply templates (CRUD). Seeds a few defaults from organization settings."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.quick_reply import QuickReply
from app.db.session import get_db_session

router = APIRouter(prefix="/quick-replies", tags=["quick-replies"])
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


class QuickReplyIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=4000)
    sort_order: int = 0


def _serialize(item: QuickReply) -> dict[str, Any]:
    return {"id": item.id, "title": item.title, "text": item.text, "sort_order": item.sort_order}


async def _seed_defaults(session: AsyncSession) -> None:
    """First use: create starter templates filled from the organization profile."""
    from app.services.org_settings_service import OrgSettingsService

    org = await OrgSettingsService.get_settings(session)
    defaults = [
        ("Salom", "Assalomu alaykum! Murojaatingiz uchun rahmat. Savolingizni batafsil yozib qoldiring."),
        ("Manzil", f"📍 Ofis manzilimiz: {OrgSettingsService.address_text(org)}"),
        ("Ish vaqti", f"🕘 Ish vaqtimiz: {org.working_hours}"),
        ("Telefon", f"📞 Biz bilan bog'lanish: {OrgSettingsService.phone_text(org)}"),
        ("Telefon so'rash", "Yuristimiz siz bilan bog'lanishi uchun telefon raqamingizni yozib qoldiring."),
    ]
    for order, (title, text) in enumerate(defaults):
        session.add(QuickReply(title=title, text=text, sort_order=order))
    await session.commit()


@router.get("")
async def list_quick_replies(session: SessionDep) -> list[dict[str, Any]]:
    count = (await session.execute(select(func.count(QuickReply.id)))).scalar() or 0
    if count == 0:
        await _seed_defaults(session)
    res = await session.execute(select(QuickReply).order_by(QuickReply.sort_order, QuickReply.id))
    return [_serialize(item) for item in res.scalars().all()]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_quick_reply(payload: QuickReplyIn, session: SessionDep) -> dict[str, Any]:
    item = QuickReply(title=payload.title.strip(), text=payload.text.strip(), sort_order=payload.sort_order)
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return _serialize(item)


async def _get(session: AsyncSession, reply_id: int) -> QuickReply:
    item = (await session.execute(select(QuickReply).where(QuickReply.id == reply_id))).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shablon topilmadi")
    return item


@router.put("/{reply_id}")
async def update_quick_reply(reply_id: int, payload: QuickReplyIn, session: SessionDep) -> dict[str, Any]:
    item = await _get(session, reply_id)
    item.title = payload.title.strip()
    item.text = payload.text.strip()
    item.sort_order = payload.sort_order
    await session.commit()
    return _serialize(item)


@router.delete("/{reply_id}")
async def delete_quick_reply(reply_id: int, session: SessionDep) -> dict[str, bool]:
    await session.delete(await _get(session, reply_id))
    await session.commit()
    return {"ok": True}

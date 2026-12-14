"""Admin API for the weekly Lex.uz law-news digest: settings, a preview and the send history."""

from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.law_update import LawDigest, LawDigestConfig, LawUpdateOptOut
from app.db.session import get_db_session
from app.services import law_updates

router = APIRouter(prefix="/law-updates", tags=["law-updates"])
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]


class LawDigestConfigIn(BaseModel):
    enabled: bool | None = None
    weekday: int | None = Field(default=None, ge=0, le=6, description="0 = dushanba ... 6 = yakshanba")
    hour: int | None = Field(default=None, ge=0, le=23, description="Toshkent vaqti")
    minute: int | None = Field(default=None, ge=0, le=59)
    max_items: int | None = Field(default=None, ge=law_updates.MIN_ITEMS, le=law_updates.MAX_ITEMS)


def _iso(moment: datetime | None) -> str | None:
    return moment.isoformat() if moment is not None else None


async def _config_out(session: AsyncSession, row: LawDigestConfig) -> dict[str, Any]:
    opted_out = (await session.execute(select(func.count()).select_from(LawUpdateOptOut))).scalar() or 0
    return {
        "enabled": row.enabled,
        "weekday": row.weekday,
        "hour": row.hour,
        "minute": row.minute,
        "max_items": row.max_items,
        "opted_out_users": int(opted_out),
        "feeds": law_updates.FEED_URLS,
    }


@router.get("/config")
async def get_law_digest_config(session: SessionDep) -> dict[str, Any]:
    return await _config_out(session, await law_updates.get_config(session))


@router.put("/config")
async def update_law_digest_config(payload: LawDigestConfigIn, session: SessionDep) -> dict[str, Any]:
    try:
        row = await law_updates.update_config(session, **payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    return await _config_out(session, row)


@router.get("/preview")
async def preview_law_digest(
    session: SessionDep, lang: Annotated[Literal["uz", "ru"], Query()] = "uz"
) -> dict[str, Any]:
    """The digest as it would look now for the last 7 days. Nothing is stored or sent."""
    try:
        text, count = await law_updates.preview(session, lang)
    except law_updates.FeedError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Lex.uz: {exc}") from exc
    return {"language": lang, "item_count": count, "text": text}


def _digest_out(d: LawDigest) -> dict[str, Any]:
    return {
        "id": d.id,
        "week_key": d.week_key,
        "language": d.language,
        "period_start": _iso(d.period_start),
        "period_end": _iso(d.period_end),
        "item_count": d.item_count,
        "status": d.status,
        "sent_count": d.sent_count,
        "blocked_count": d.blocked_count,
        "failed_count": d.failed_count,
        "created_at": _iso(d.created_at),
        "finished_at": _iso(d.finished_at),
        "text": d.text,
    }


@router.get("/digests")
async def list_law_digests(session: SessionDep) -> list[dict[str, Any]]:
    return [_digest_out(d) for d in await law_updates.recent_digests(session)]

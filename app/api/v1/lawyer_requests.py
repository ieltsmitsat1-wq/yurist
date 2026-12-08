"""Admin API for client requests to the lawyer (TZ F5.5)."""

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.lawyer_request import LawyerRequest
from app.db.models.user import User
from app.db.session import get_db_session
from app.services.lawyer_request_service import LawyerRequestService, decode_attachments

router = APIRouter(prefix="/lawyer-requests", tags=["lawyer-requests"])
SessionDep = Annotated[AsyncSession, Depends(get_db_session)]

StatusLiteral = Literal["new", "accepted", "called", "rejected", "closed"]


class RequestUpdate(BaseModel):
    status: StatusLiteral | None = None
    lawyer_note: str | None = Field(default=None, max_length=5000)
    notify_client: bool = True


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()


def serialize_request(request: LawyerRequest, user: User | None) -> dict[str, Any]:
    return {
        "id": request.id,
        "user_id": request.user_id,
        "client_name": user.full_name if user else None,
        "client_phone": user.phone_number if user else None,
        "client_telegram_id": user.telegram_id if user else None,
        "region": request.region,
        "summary": request.summary,
        "contact_time": request.contact_time,
        "attachments_count": len(decode_attachments(request.attachments)),
        "status": request.status,
        "lawyer_note": request.lawyer_note,
        "handled_by": request.handled_by,
        "created_at": _iso(request.created_at),
        "responded_at": _iso(request.responded_at),
        "status_changed_at": _iso(request.status_changed_at),
    }


@router.get("")
async def list_requests(
    session: SessionDep,
    request_status: Annotated[StatusLiteral | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> list[dict[str, Any]]:
    stmt = (
        select(LawyerRequest, User)
        .join(User, User.id == LawyerRequest.user_id)
        .order_by(LawyerRequest.id.desc())
        .limit(limit)
    )
    if request_status:
        stmt = stmt.where(LawyerRequest.status == request_status)
    rows = (await session.execute(stmt)).all()
    return [serialize_request(request, user) for request, user in rows]


@router.get("/stats")
async def request_stats(session: SessionDep) -> dict[str, Any]:
    return {
        "counts": await LawyerRequestService.status_counts(session),
        "avg_response_minutes": await LawyerRequestService.avg_response_minutes(session),
    }


@router.patch("/{request_id}")
async def update_request(
    request_id: int, payload: RequestUpdate, session: SessionDep
) -> dict[str, Any]:
    request = await LawyerRequestService.get(session, request_id)
    if request is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Murojaat topilmadi")

    status_changed = payload.status is not None and payload.status != request.status
    if payload.status is not None and status_changed:
        await LawyerRequestService.set_status(
            session, request, payload.status, handled_by="Admin panel"
        )
    if "lawyer_note" in payload.model_fields_set:
        await LawyerRequestService.set_note(session, request, payload.lawyer_note)

    notified = False
    if status_changed and payload.notify_client:
        from app.bot.bot_instance import bot
        from app.bot.handlers.public.lawyer_request import notify_client_status

        notified = await notify_client_status(bot, session, request)

    user = await session.get(User, request.user_id)
    return {**serialize_request(request, user), "client_notified": notified}

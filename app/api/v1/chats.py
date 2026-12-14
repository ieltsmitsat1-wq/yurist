"""Chat inbox and conversation history endpoints for web admin dashboard."""

import logging
from io import BytesIO
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.bot_instance import bot
from app.core.redis import get_redis_client
from app.db.models.chat_message import ChatMessage
from app.db.session import get_db_session
from app.services.chat_service import ChatService

router = APIRouter(prefix="/chats", tags=["chats"])
logger = logging.getLogger(__name__)


class SendMessageRequest(BaseModel):
    text: str


@router.get("")
async def list_dialogs(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    lead_status: str | None = None,
) -> list[dict[str, Any]]:
    """List dialog threads with latest message snippet and client details, optionally by lead status."""
    return await ChatService.get_dialogs_list(session=session, limit=limit, lead_status=lead_status)


@router.get("/{user_id}")
async def get_user_messages(
    user_id: int,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=2000)] = 500,
) -> list[dict[str, Any]]:
    """Fetch the newest messages of a user dialog, oldest first."""
    messages = await ChatService.get_conversation(session=session, user_id=user_id, limit=limit)
    return [
        {
            "id": m.id,
            "user_id": m.user_id,
            "telegram_id": m.telegram_id,
            "sender_type": m.sender_type,
            "message_type": m.message_type,
            "text": m.text,
            "media_url": m.media_url,
            "telegram_message_id": m.telegram_message_id,
            "is_business": m.is_business,
            "created_at": m.created_at.isoformat() if m.created_at else None,
        }
        for m in messages
    ]


@router.get("/{user_id}/receipts/{message_id}")
async def get_receipt_image(
    user_id: int,
    message_id: int,
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    """Proxy a stored Telegram receipt image to authenticated admin clients."""
    stmt = select(ChatMessage).where(
        ChatMessage.id == message_id,
        ChatMessage.user_id == user_id,
        ChatMessage.message_type == "photo",
    )
    result = await session.execute(stmt)
    message = result.scalar_one_or_none()
    if not message or not message.media_url:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Receipt image not found")

    try:
        file_info = await bot.get_file(message.media_url)
        if not file_info.file_path:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Receipt file is no longer available",
            )
        buffer = BytesIO()
        await bot.download_file(file_info.file_path, destination=buffer)
        return Response(
            content=buffer.getvalue(),
            media_type="image/jpeg",
            headers={"Cache-Control": "private, max-age=300"},
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("Failed to load receipt image %d for user %d: %s", message_id, user_id, exc)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Receipt image could not be loaded",
        ) from exc


@router.post("/{user_id}/send", status_code=status.HTTP_201_CREATED)
async def send_lawyer_reply(
    user_id: int,
    payload: SendMessageRequest,
    session: Annotated[AsyncSession, Depends(get_db_session)],
    redis_client: Annotated[Any, Depends(get_redis_client)],
) -> dict[str, Any]:
    """Lawyer sends a direct reply to the client via Telegram Bot or Instagram Direct from the admin dashboard."""
    if not payload.text or not payload.text.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Message text cannot be empty"
        )

    try:
        msg = await ChatService.send_lawyer_reply(
            session=session,
            bot=bot,
            user_id=user_id,
            text=payload.text.strip(),
            redis_client=redis_client,
        )
        return {
            "ok": True,
            "id": msg.id,
            "user_id": msg.user_id,
            "sender_type": msg.sender_type,
            "text": msg.text,
            "created_at": msg.created_at.isoformat() if msg.created_at else None,
        }
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to send message: {e}",
        )

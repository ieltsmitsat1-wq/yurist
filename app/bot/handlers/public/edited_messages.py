"""Save a client's edits of their own messages in the CRM history."""

from aiogram import F, Router
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.user import User
from app.services import chat_capture
from app.services.consent_service import ConsentService

router = Router(name="edited_messages")


@router.edited_message(F.chat.type == "private")
async def handle_edited_message(
    message: Message, session: AsyncSession, user: User | None = None
) -> None:
    """The original stays as it was; the new wording is added as a separate CRM line."""
    if user is None or message.business_connection_id:
        return
    if not await ConsentService.has_accepted(session, user):
        return
    message_type, text, media_url = chat_capture.describe_message(message)
    ctx, token = chat_capture.start_capture(
        user.telegram_id, actor_is_staff=False, is_callback=False
    )
    try:
        await chat_capture.record_incoming(
            ctx,
            user,
            message_type=message_type,
            text=f"✏️ Tahrirlandi:\n{text}",
            media_url=media_url,
            telegram_message_id=message.message_id,
        )
    finally:
        chat_capture.current_capture.reset(token)

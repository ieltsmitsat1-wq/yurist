"""Save every private-chat message and button press, and every bot reply, for the CRM."""

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware, Bot
from aiogram.client.session.middlewares.base import (
    BaseRequestMiddleware,
    NextRequestMiddlewareType,
)
from aiogram.methods import (
    EditMessageCaption,
    EditMessageText,
    ForwardMessage,
    SendAnimation,
    SendAudio,
    SendContact,
    SendDice,
    SendDocument,
    SendInvoice,
    SendLocation,
    SendMediaGroup,
    SendMessage,
    SendPhoto,
    SendPoll,
    SendSticker,
    SendVenue,
    SendVideo,
    SendVideoNote,
    SendVoice,
    TelegramMethod,
)
from aiogram.methods.base import Response, TelegramType
from aiogram.types import CallbackQuery, Message, TelegramObject

from app.db.models.user import User
from app.services import chat_capture
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

SEND_METHODS: tuple[type[TelegramMethod[Any]], ...] = (
    SendMessage,
    SendPhoto,
    SendDocument,
    SendVoice,
    SendAudio,
    SendVideo,
    SendVideoNote,
    SendAnimation,
    SendSticker,
    SendContact,
    SendLocation,
    SendVenue,
    SendPoll,
    SendDice,
    SendInvoice,
    SendMediaGroup,
    ForwardMessage,
)
EDIT_METHODS: tuple[type[TelegramMethod[Any]], ...] = (EditMessageText, EditMessageCaption)


class ChatCaptureMiddleware(BaseMiddleware):
    """Outer message/callback middleware, registered after the terms-of-use gate.

    Writes the client's message (any content type) or button press before routing, so it is
    saved even when no handler matches, a handler fails or a section forgets to log it, and
    opens the capture that lets ``ChatCaptureRequestMiddleware`` save the bot's replies.
    Groups and Telegram Business chats keep their own logging.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user: User | None = data.get("user")
        if (
            not isinstance(event, (Message, CallbackQuery))
            or user is None
            or getattr(event, "business_connection_id", None)
            or data.get("is_business")
            or _chat_type(event) != "private"
        ):
            return await handler(event, data)

        ctx, token = chat_capture.start_capture(
            user.telegram_id,
            actor_is_staff=UserService.is_lawyer(user),
            is_callback=isinstance(event, CallbackQuery),
        )
        try:
            if isinstance(event, Message):
                message_type, text, media_url = chat_capture.describe_message(event)
                if event.forward_origin is not None:
                    text = f"↪️ Uzatilgan xabar\n{text}"
                await chat_capture.record_incoming(
                    ctx,
                    user,
                    message_type=message_type,
                    text=text,
                    media_url=media_url,
                    telegram_message_id=event.message_id,
                )
            else:
                await chat_capture.record_incoming(
                    ctx,
                    user,
                    message_type="button",
                    text=chat_capture.describe_callback(event),
                )
            return await handler(event, data)
        finally:
            chat_capture.current_capture.reset(token)


def _chat_type(event: Message | CallbackQuery) -> str | None:
    if isinstance(event, Message):
        return event.chat.type
    if isinstance(event.message, Message):
        return event.message.chat.type
    return None


class ChatCaptureRequestMiddleware(BaseRequestMiddleware):
    """Bot API middleware: saves what the bot sends while a capture is open.

    Sends outside a client's update (scheduled broadcasts, admin panel actions) are left to
    their own code, so a daily push does not flood every dialog.
    """

    async def __call__(
        self,
        make_request: NextRequestMiddlewareType[TelegramType],
        bot: Bot,
        method: TelegramMethod[TelegramType],
    ) -> Response[TelegramType]:
        response = await make_request(bot, method)
        ctx = chat_capture.current_capture.get()
        if ctx is None or getattr(method, "business_connection_id", None):
            return response
        is_send = isinstance(method, SEND_METHODS)
        is_edit = ctx.is_callback and isinstance(method, EDIT_METHODS)
        if not (is_send or is_edit):
            return response
        # Sessions return the decoded result itself, despite the ``Response`` annotation
        result = response.result if isinstance(response, Response) else response
        try:
            await self._record(ctx, result)
        except Exception:
            logger.exception("Could not save a bot message for the CRM")
        return response

    @staticmethod
    async def _record(ctx: chat_capture.CaptureContext, result: Any) -> None:
        if isinstance(result, Message):
            await chat_capture.record_outgoing(ctx, result)
        elif isinstance(result, list):
            for item in result:
                if isinstance(item, Message):
                    await chat_capture.record_outgoing(ctx, item)

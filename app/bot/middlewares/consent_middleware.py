"""Keep the bot closed in private chats until the user accepts the current terms of use."""

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import consent_texts as ct
from app.bot.handlers.public.consent import CALLBACK_PREFIX, consent_lang, send_consent_prompt
from app.db.models.user import User
from app.services.consent_service import ConsentService

logger = logging.getLogger(__name__)


def _chat_type(event: Message | CallbackQuery) -> str | None:
    if isinstance(event, Message):
        return event.chat.type
    if isinstance(event.message, Message):
        return event.message.chat.type
    return None


class ConsentMiddleware(BaseMiddleware):
    """Outer message/callback middleware.

    Until the newest answer of the user accepts the current terms version, every private
    message (``/start`` included) gets the terms screen instead of its handler, and every
    button other than the consent buttons is refused. Groups ask in the group handler itself,
    and Telegram Business chats (clients writing to the lawyer's own account) are not gated.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if not isinstance(event, (Message, CallbackQuery)) or event.from_user is None:
            return await handler(event, data)
        if getattr(event, "business_connection_id", None) or data.get("is_business"):
            return await handler(event, data)
        # Telegram's payment receipts must always reach the payment handlers, or money is lost.
        if isinstance(event, Message) and (event.successful_payment or event.refunded_payment):
            return await handler(event, data)
        if _chat_type(event) not in ("private", None):
            return await handler(event, data)
        if isinstance(event, CallbackQuery) and (event.data or "").startswith(CALLBACK_PREFIX):
            return await handler(event, data)

        user: User | None = data.get("user")
        session: AsyncSession | None = data.get("session")
        if user is None or session is None:
            return await handler(event, data)
        if await ConsentService.has_accepted(session, user):
            return await handler(event, data)

        lang = consent_lang(user, event.from_user)
        if isinstance(event, CallbackQuery):
            await event.answer(ct.MESSAGES[lang]["blocked_alert"], show_alert=True)
            if isinstance(event.message, Message):
                await send_consent_prompt(event.message, lang)
            return None

        await send_consent_prompt(event, lang)
        return None

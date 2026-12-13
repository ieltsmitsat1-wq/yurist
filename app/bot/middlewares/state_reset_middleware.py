"""Leave any multi-step section when the user sends a command or a main menu button."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, TelegramObject

from app.bot.keyboards.keyboards import MAIN_MENU_TEXTS


def is_section_switch(text: str | None) -> bool:
    """True for slash commands and main menu buttons."""
    if not text:
        return False
    return text.startswith("/") or text in MAIN_MENU_TEXTS


class StateResetMiddleware(BaseMiddleware):
    """Outer message middleware: clears FSM state before routing, so filters see no state."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        state: FSMContext | None = data.get("state")
        if (
            state is not None
            and isinstance(event, Message)
            and is_section_switch(event.text)
            and await state.get_state() is not None
        ):
            await state.clear()
            data["raw_state"] = None  # state filters read this, cached before the clear
        return await handler(event, data)

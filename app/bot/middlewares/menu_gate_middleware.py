"""Hide main-menu sections switched off in the admin panel from clients (team members see all)."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot import menu_sections
from app.bot.keyboards.keyboards import main_menu_kb
from app.db.models.user import User
from app.services.bot_menu_service import BotMenuService


class MenuGateMiddleware(BaseMiddleware):
    """Outer message/callback middleware.

    Marks whether the update comes from a lawyer/admin (so ``main_menu_kb`` shows them every
    section) and answers clients who open a switched-off section by button or slash command.
    """

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if not isinstance(event, (Message, CallbackQuery)) or event.from_user is None:
            return await handler(event, data)

        session: AsyncSession | None = data.get("session")
        if session is not None:
            await BotMenuService.ensure_fresh(session)

        is_team = menu_sections.is_team_member(event.from_user.id)
        token = menu_sections.viewer_is_team.set(is_team)
        try:
            if isinstance(event, Message) and event.chat.type == "private" and not is_team:
                section = menu_sections.section_for_text(event.text)
                if section is not None and not menu_sections.is_open_to_clients(section.key):
                    user: User | None = data.get("user")
                    lang = "ru" if user and user.language == "ru" else "uz"
                    await event.answer(menu_sections.COMING_SOON[lang], reply_markup=main_menu_kb(lang))
                    return None
            return await handler(event, data)
        finally:
            menu_sections.viewer_is_team.reset(token)

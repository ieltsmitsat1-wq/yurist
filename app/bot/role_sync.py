"""Make a Telegram user's new team role take effect in the bot right away.

Role checks in handlers read the database live, but three things are cached per person and
must be pushed when a role changes: the bot's team snapshot (full main menu), the person's
own slash-command menu, and the reply keyboard already shown in their chat.
"""

import logging

from aiogram import Bot

from app.bot import menu_sections
from app.bot.handlers.public.commands import set_member_commands
from app.bot.keyboards.keyboards import main_menu_kb
from app.services.access_service import AccessService
from app.services.bot_menu_service import BotMenuService
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

ROLE_NOTICE = {
    "lawyer": {
        "uz": "✅ Sizga <b>Yurist</b> roli berildi. Barcha bo'limlar va yurist buyruqlari ochildi.",
        "ru": "✅ Вам назначена роль <b>Юрист</b>. Открыты все разделы и команды юриста.",
    },
    "admin": {
        "uz": "✅ Sizga <b>Admin</b> roli berildi. Barcha bo'limlar va xodim buyruqlari ochildi.",
        "ru": "✅ Вам назначена роль <b>Админ</b>. Открыты все разделы и команды сотрудника.",
    },
    None: {
        "uz": "ℹ️ Hisobingiz oddiy mijoz rejimiga o'tkazildi.",
        "ru": "ℹ️ Ваш аккаунт переведён в обычный режим клиента.",
    },
}


async def apply_role_change(bot: Bot, telegram_id: int) -> None:
    """Refresh the snapshot, the person's command menu and their keyboard after a role change."""
    if telegram_id <= 0:  # notification groups have no personal menu
        return
    from app.db.session import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        await BotMenuService.refresh_snapshot(session)
        if await AccessService.is_lawyer(session, telegram_id):
            role: str | None = "lawyer"
        elif telegram_id in await AccessService.get_active_admin_ids(session):
            role = "admin"
        else:
            role = None
        user = await UserService.get_by_telegram_id(session, telegram_id)
        lang = "ru" if user and user.language == "ru" else "uz"

    await set_member_commands(bot, telegram_id, is_staff=role is not None)

    token = menu_sections.viewer_is_team.set(role is not None)
    try:
        keyboard = main_menu_kb(lang)
    finally:
        menu_sections.viewer_is_team.reset(token)
    try:
        await bot.send_message(telegram_id, ROLE_NOTICE[role][lang], reply_markup=keyboard)
    except Exception as exc:  # noqa: BLE001 - e.g. the person never started the bot
        logger.info("Could not send role notice to %s: %s", telegram_id, exc)
    logger.info("Applied role change in bot: TelegramID=%s, Role=%s", telegram_id, role)

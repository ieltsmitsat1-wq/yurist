"""Lawyer-only deadline commands: /muddat <text with date>, /muddatlar."""

import html
import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.keyboards.push_keyboards import deadline_item_kb
from app.services import deadline_service
from app.services.access_service import AccessService

logger = logging.getLogger(__name__)

router = Router(name="deadlines_router")
router.message.filter(F.chat.type == "private")

USAGE = (
    "Muddat qo'shish: <code>/muddat Sud majlisi 25.11 soat 10:00</code>\n"
    "Sana: kun.oy yoki kun.oy.yil, vaqt ixtiyoriy (bo'lmasa 09:00).\n"
    "Eslatmalar: 3 kun oldin, 1 kun oldin va o'sha kuni.\n"
    "Ro'yxat: /muddatlar"
)


async def _is_staff(session: AsyncSession, telegram_id: int) -> bool:
    if await AccessService.is_lawyer(session, telegram_id):
        return True
    return telegram_id in await AccessService.get_active_admin_ids(session)


@router.message(Command("muddat"))
async def handle_add_deadline(message: Message, command: CommandObject, session: AsyncSession) -> None:
    if message.from_user is None or not await _is_staff(session, message.from_user.id):
        return
    if not command.args:
        await message.answer(USAGE)
        return
    parsed = deadline_service.parse_deadline(command.args)
    if parsed is None:
        await message.answer("Sanani topa olmadim.\n\n" + USAGE)
        return
    deadline = await deadline_service.create_deadline(session, message.from_user.id, parsed)
    await message.answer(
        f"✅ Muddat saqlandi: <b>{html.escape(deadline.title)}</b>\n"
        f"🗓 {deadline_service.format_due(parsed.due_at)}",
        reply_markup=deadline_item_kb(deadline.id),
    )


@router.message(Command("muddatlar"))
async def handle_list_deadlines(message: Message, session: AsyncSession) -> None:
    if message.from_user is None or not await _is_staff(session, message.from_user.id):
        return
    items = await deadline_service.list_upcoming(session, message.from_user.id)
    if not items:
        await message.answer("Yaqin muddatlar yo'q.\n\n" + USAGE)
        return
    await message.answer(f"🗓 <b>Yaqin muddatlar ({len(items)})</b>")
    for item in items:
        await message.answer(
            f"<b>{html.escape(item.title)}</b>\n"
            f"{deadline_service.format_due(deadline_service.as_aware(item.due_at))}",
            reply_markup=deadline_item_kb(item.id),
        )


@router.callback_query(F.data.regexp(r"^dl:(done|del):\d+$"))
async def handle_deadline_action(callback: CallbackQuery, session: AsyncSession) -> None:
    _, action, raw_id = (callback.data or "").split(":")
    deadline = await deadline_service.get_owned(session, int(raw_id), callback.from_user.id)
    if deadline is None:
        await callback.answer("Muddat topilmadi", show_alert=True)
        return
    if action == "done":
        deadline.is_done = True
        note = "✅ Bajarildi"
    else:
        await session.delete(deadline)
        note = "🗑 O'chirildi"
    await session.commit()
    await callback.answer(note)
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.answer(note)

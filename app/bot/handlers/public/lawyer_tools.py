"""TZ F6.1–F6.3: lawyer-only commands /tahlil, /etiroz, /majlis.

Materials are kept only in FSM memory for the session and are not stored in the database.
"""

import logging

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.public.drafting import download_file, legal_context, transcribe_voice
from app.bot.handlers.public.inquiry import _send_safe_response
from app.bot.handlers.public.lawyer_request import is_staff
from app.bot.states import LawyerToolStates
from app.db.models.user import User
from app.services.ai.document import DocumentParser
from app.services.ai.lawyer_tools import (
    MAX_MATERIAL_CHARS,
    MODE_CASE,
    MODE_COUNTER,
    MODE_HEARING,
    LawyerToolsService,
)
from app.services.docx_builder import build_docx, safe_filename

logger = logging.getLogger(__name__)

router = Router(name="lawyer_tools_router")
router.message.filter(F.chat.type == "private")

COMMAND_MODES = {"tahlil": MODE_CASE, "etiroz": MODE_COUNTER, "majlis": MODE_HEARING}

MODE_TITLES = {
    MODE_CASE: "🧩 Ish tahlili",
    MODE_COUNTER: "🛡 Qarshi tomon hujjati",
    MODE_HEARING: "🎙 Majlisga tayyorgarlik",
}

_tools: LawyerToolsService | None = None


def get_tools_service() -> LawyerToolsService:
    global _tools
    if _tools is None:
        _tools = LawyerToolsService()
    return _tools


def _run_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ Tahlil qilish", callback_data="ltool:run")],
            [InlineKeyboardButton(text="✖️ Bekor qilish", callback_data="ltool:cancel")],
        ]
    )


@router.message(Command("tahlil", "etiroz", "majlis"))
async def handle_tool_entry(
    message: Message,
    command: CommandObject,
    state: FSMContext,
    session: AsyncSession,
) -> None:
    if not message.from_user or not await is_staff(session, message.from_user.id):
        return  # silently ignore for clients: these commands are not public
    mode = COMMAND_MODES[command.command.lower()]
    await state.set_state(LawyerToolStates.collecting)
    await state.update_data(tool_mode=mode, materials=[])
    await message.answer(
        f"<b>{MODE_TITLES[mode]}</b>\n\n"
        "Materiallarni yuboring: PDF, Word, TXT fayllar, matn yoki ovoz. "
        "Bir nechta xabar yuborish mumkin. Tayyor bo'lgach «✅ Tahlil qilish»ni bosing.\n\n"
        "<i>Materiallar bazada saqlanmaydi.</i>"
    )


async def _extract(message: Message, bot: Bot, lang: str) -> str | None:
    if message.document:
        name = message.document.file_name or "fayl.pdf"
        if name.lower().rsplit(".", 1)[-1] not in ("pdf", "docx", "txt"):
            return None
        data = await download_file(bot, message.document.file_id)
        return f"[{name}]\n{DocumentParser.extract_text(name, data)}"
    if message.voice:
        return await transcribe_voice(bot, message.voice.file_id, lang)
    return message.text or message.caption


@router.message(LawyerToolStates.collecting)
async def handle_tool_material(
    message: Message, state: FSMContext, bot: Bot, user: User | None = None
) -> None:
    lang = user.language if user else "uz"
    try:
        text = await _extract(message, bot, lang)
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not read lawyer material: %s", e)
        await message.answer("Faylni o'qib bo'lmadi. Boshqa formatda yuboring.")
        return
    if not text or not text.strip():
        await message.answer("PDF, Word, TXT fayl, matn yoki ovoz yuboring.")
        return
    materials: list[str] = list((await state.get_data()).get("materials") or [])
    materials.append(text.strip())
    total = sum(len(m) for m in materials)
    await state.update_data(materials=materials)
    note = (
        f"\n⚠️ Hajm {MAX_MATERIAL_CHARS} belgidan oshdi — tahlilga boshidagi qismi olinadi."
        if total > MAX_MATERIAL_CHARS
        else ""
    )
    await message.answer(
        f"📥 Qo'shildi: {len(materials)} ta material, {total} belgi.{note}", reply_markup=_run_kb()
    )


@router.callback_query(LawyerToolStates.collecting, F.data == "ltool:cancel")
async def handle_tool_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer("Bekor qilindi")
    if isinstance(callback.message, Message):
        await callback.message.edit_reply_markup(reply_markup=None)


@router.callback_query(LawyerToolStates.collecting, F.data == "ltool:run")
async def handle_tool_run(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
    user: User | None = None,
) -> None:
    await callback.answer()
    if not isinstance(callback.message, Message) or not callback.from_user:
        return
    if not await is_staff(session, callback.from_user.id):
        await state.clear()
        return
    data = await state.get_data()
    await state.clear()
    mode = str(data.get("tool_mode") or MODE_CASE)
    materials = "\n\n---\n\n".join(str(m) for m in data.get("materials") or [])
    lang = user.language if user else "uz"
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer("⏳ Tahlil qilinmoqda, bu bir daqiqagacha vaqt olishi mumkin...")
    await bot.send_chat_action(chat_id=callback.message.chat.id, action="typing")
    try:
        context = await legal_context(materials[:1500], session)
        result = await get_tools_service().run(mode, materials, lang, legal_context=context)
    except Exception as e:  # noqa: BLE001
        logger.error("Lawyer tool %s failed: %s", mode, e)
        await callback.message.answer("Tahlilda xatolik yuz berdi. Qayta urinib ko'ring.")
        return

    await _send_safe_response(callback.message, f"<b>{MODE_TITLES[mode]}</b>\n\n{result.analysis}")
    if result.document:
        await callback.message.answer_document(
            BufferedInputFile(
                build_docx(result.document.title, result.document.body),
                filename=safe_filename(result.document.title),
            ),
            caption="📄 E'tiroz loyihasi. [_____] joylarni to'ldiring.",
        )

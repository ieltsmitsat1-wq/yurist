"""/sozlash: lawyers test the bot's answers and teach it with corrections.

Only people marked as lawyer (or admin) in the CRM can use it. The lawyer writes a
question as a client would, sees the exact answer a client would get, and if it is
not right writes how to answer instead. The correction is saved and used for all
future answers on every channel; the answer is regenerated so the effect is visible.
Test questions are not saved as inquiries and do not spend question credits.
"""

import html
import logging

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.public.lawyer_request import is_staff
from app.bot.states import AnswerTuningStates
from app.db.models.answer_guideline import AnswerGuideline
from app.db.models.user import User
from app.services import answer_guideline_service as guidelines
from app.services.ai.llm_client import LLMService
from app.services.ai.rag import RAGService
from app.services.inquiry_service import InquiryService

logger = logging.getLogger(__name__)

router = Router(name="answer_tuning_router")
router.message.filter(F.chat.type == "private")

MAX_INSTRUCTION_CHARS = 2000
# Telegram caps messages at 4096 chars; leave room for the header, footer and HTML escaping.
MAX_PREVIEW_CHARS = 3000

CTA_PREVIEW = {
    "phone_consultation": "📞 Telefon orqali konsultatsiya",
    "office_consultation": "🏢 Ofisda konsultatsiya",
}


_llm: LLMService | None = None
_rag: RAGService | None = None


def _services() -> tuple[LLMService, RAGService]:
    global _llm, _rag
    if _llm is None:
        _llm = LLMService()
    if _rag is None:
        _rag = RAGService()
    return _llm, _rag


def _review_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✏️ Tuzatish", callback_data="sozlash:fix"),
                InlineKeyboardButton(text="✅ Yaxshi", callback_data="sozlash:ok"),
            ],
            [
                InlineKeyboardButton(text="📋 Ko'rsatmalar", callback_data="sozlash:list"),
                InlineKeyboardButton(text="🚪 Chiqish", callback_data="sozlash:exit"),
            ],
        ]
    )


def _menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📋 Ko'rsatmalar", callback_data="sozlash:list"),
                InlineKeyboardButton(text="🚪 Chiqish", callback_data="sozlash:exit"),
            ]
        ]
    )


INTRO_TEXT = (
    "🛠 <b>Bot javoblarini sozlash</b>\n\n"
    "1. Mijoz yozadigandek savol yozing, bot mijozga qanday javob berishini ko'rasiz.\n"
    "2. Javob yoqmasa «✏️ Tuzatish»ni bosing va qanday javob berish kerakligini yozing "
    "(qoida ham, to'liq namunaviy javob ham bo'ladi).\n"
    "3. Ko'rsatma saqlanadi va bundan keyin Telegram, Instagram va guruhlardagi barcha "
    "o'xshash javoblarda qo'llanadi.\n\n"
    "<i>Test savollari bazaga murojaat sifatida yozilmaydi.</i>\n\n"
    "Savolingizni yozing 👇"
)


async def _generate(session: AsyncSession, question: str, lang: str) -> tuple[str, str]:
    """Produce the same answer a client would get (without saving or spending credits)."""
    llm, rag = _services()
    rag_context = await rag.search_relevant_laws(question, session=session, limit=3)
    examples = await InquiryService(llm_service=llm, rag_service=rag).get_approved_response_examples(
        session=session, question_text=question, language=lang
    )
    analysis = await llm.analyze_legal_inquiry(
        question=question,
        language=lang,
        rag_context=rag_context,
        approved_response_examples=examples,
    )
    return analysis.response_text, analysis.cta_type


def _format_review(answer: str, cta: str) -> str:
    """Answer preview for the lawyer, kept under Telegram's 4096-char limit."""
    button = CTA_PREVIEW.get(cta)
    footer = f"\n\n<i>Javob ostidagi tugma: {button}</i>" if button else ""
    footer += "\n\n<i>Yoqmasa «✏️ Tuzatish»ni bosing yoki keyingi xabaringizda yozing.</i>"
    body = answer
    if len(body) > MAX_PREVIEW_CHARS:
        body = body[: MAX_PREVIEW_CHARS - 1] + "…"
    return f"🤖 <b>Mijoz ko'radigan javob:</b>\n\n{html.escape(body)}{footer}"


async def _answer_and_show(
    message: Message, state: FSMContext, session: AsyncSession, question: str, lang: str
) -> None:
    # Leave instruction mode before the slow AI call: a message sent meanwhile, or after
    # a failure, must never be saved as a correction.
    await state.set_state(AnswerTuningStates.waiting_question)
    waiting = await message.answer("⏳ Javob tayyorlanmoqda...")
    try:
        answer, cta = await _generate(session, question, lang)
    except Exception as e:  # noqa: BLE001
        logger.error("Answer tuning generation failed: %s", e)
        await waiting.edit_text("⚠️ Javob tayyorlab bo'lmadi, birozdan keyin qayta urinib ko'ring.")
        return

    await state.set_state(AnswerTuningStates.reviewing)
    await state.update_data(question=question, answer=answer, pending_text=None)
    text = _format_review(answer, cta)
    try:
        await waiting.edit_text(text, reply_markup=_review_kb())
    except Exception as e:  # noqa: BLE001
        logger.warning("Could not edit tuning preview, sending a new message: %s", e)
        await message.answer(text, reply_markup=_review_kb())


async def _save_and_regenerate(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    instruction: str,
    author_id: int | None,
    author_name: str | None,
    lang: str,
) -> None:
    """Store the lawyer's correction, then show the answer produced with it."""
    data = await state.get_data()
    question = str(data.get("question", ""))
    await state.set_state(AnswerTuningStates.waiting_question)
    await guidelines.add_guideline(
        session,
        instruction=instruction[:MAX_INSTRUCTION_CHARS],
        question=question,
        bot_answer=str(data.get("answer", "")),
        telegram_id=author_id,
        name=author_name,
    )
    if not question:
        await message.answer("✅ Ko'rsatma saqlandi. Test savolini yozing 👇")
        return
    await message.answer("✅ Ko'rsatma saqlandi. Endi shu ko'rsatma bilan qayta javob beraman:")
    await _answer_and_show(message, state, session, question, lang)


def _lang(user: User | None) -> str:
    return "ru" if user and user.language == "ru" else "uz"


def _choice_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✏️ Bu ko'rsatma, saqla", callback_data="sozlash:as_fix")],
            [InlineKeyboardButton(text="❓ Bu yangi test savoli", callback_data="sozlash:as_question")],
        ]
    )


@router.message(Command("sozlash"))
async def handle_tuning_entry(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if not message.from_user or not await is_staff(session, message.from_user.id):
        return  # not public: ignore for clients
    await state.set_state(AnswerTuningStates.waiting_question)
    await message.answer(INTRO_TEXT, reply_markup=_menu_kb())


@router.message(AnswerTuningStates.waiting_question, F.text)
async def handle_test_question(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    await _answer_and_show(message, state, session, message.text or "", _lang(user))


@router.message(AnswerTuningStates.reviewing, F.text)
async def handle_text_after_answer(message: Message, state: FSMContext) -> None:
    """After an answer, a typed text may be a correction or a new question: ask which."""
    await state.update_data(pending_text=message.text or "")
    await message.answer("Bu xabar nima?", reply_markup=_choice_kb())


@router.message(AnswerTuningStates.waiting_instruction, F.text)
async def handle_instruction(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    instruction = (message.text or "").strip()
    if len(instruction) < 3:
        await message.answer("Ko'rsatmani biroz batafsilroq yozing.")
        return
    sender = message.from_user
    await _save_and_regenerate(
        message,
        state,
        session,
        instruction,
        sender.id if sender else None,
        sender.full_name if sender else None,
        _lang(user),
    )


@router.callback_query(F.data.in_({"sozlash:as_fix", "sozlash:as_question"}))
async def handle_pending_choice(
    callback: CallbackQuery, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    if not await _staff_callback(callback, session) or not isinstance(callback.message, Message):
        return
    pending = str((await state.get_data()).get("pending_text") or "").strip()
    await callback.answer()
    if not pending or await state.get_state() != AnswerTuningStates.reviewing.state:
        await callback.message.answer("Xabar topilmadi, qaytadan yozing.")
        return
    await state.update_data(pending_text=None)
    if callback.data == "sozlash:as_question":
        await _answer_and_show(callback.message, state, session, pending, _lang(user))
        return
    if len(pending) < 3:
        await callback.message.answer("Ko'rsatmani biroz batafsilroq yozing.")
        return
    await _save_and_regenerate(
        callback.message,
        state,
        session,
        pending,
        callback.from_user.id,
        callback.from_user.full_name,
        _lang(user),
    )


@router.message(AnswerTuningStates.waiting_question)
@router.message(AnswerTuningStates.reviewing)
@router.message(AnswerTuningStates.waiting_instruction)
async def handle_non_text(message: Message) -> None:
    await message.answer("Iltimos, matn ko'rinishida yozing. Chiqish uchun /menu.")


async def _staff_callback(callback: CallbackQuery, session: AsyncSession) -> bool:
    if not await is_staff(session, callback.from_user.id):
        await callback.answer()
        return False
    return True


@router.callback_query(F.data == "sozlash:fix")
async def handle_fix(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    if not await _staff_callback(callback, session):
        return
    await state.set_state(AnswerTuningStates.waiting_instruction)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(
            "✏️ Nima yoqmadi va qanday javob berish kerak? Erkin yozing, masalan:\n"
            "• «Bunday savolda avval qaysi hujjatlari borligini so'ra»\n"
            "• «Javobni qisqaroq yoz, moddani aytma»\n"
            "• yoki to'g'ri javobning o'zini yozing."
        )


@router.callback_query(F.data == "sozlash:ok")
async def handle_ok(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    if not await _staff_callback(callback, session):
        return
    await state.set_state(AnswerTuningStates.waiting_question)
    await callback.answer("👍")
    if isinstance(callback.message, Message):
        await callback.message.answer("Yaxshi. Keyingi test savolini yozing 👇", reply_markup=_menu_kb())


@router.callback_query(F.data == "sozlash:exit")
async def handle_exit(callback: CallbackQuery, state: FSMContext, session: AsyncSession) -> None:
    if not await _staff_callback(callback, session):
        return
    await state.clear()
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer("Sozlash rejimidan chiqdingiz. Qayta kirish: /sozlash")


def _list_view(items: list[AnswerGuideline]) -> tuple[str, InlineKeyboardMarkup | None]:
    if not items:
        return "📋 Hozircha saqlangan ko'rsatma yo'q.", None
    lines = ["📋 <b>Faol ko'rsatmalar</b> (eng yangisi birinchi):\n"]
    rows = []
    for g in items:
        text = g.instruction if len(g.instruction) <= 300 else g.instruction[:299] + "…"
        lines.append(f"<b>#{g.id}</b> {html.escape(text)}")
        rows.append([InlineKeyboardButton(text=f"🗑 #{g.id} ni o'chirish", callback_data=f"sozlash:del:{g.id}")])
    return "\n\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


@router.callback_query(F.data == "sozlash:list")
async def handle_list(callback: CallbackQuery, session: AsyncSession) -> None:
    if not await _staff_callback(callback, session):
        return
    text, kb = _list_view(await guidelines.list_active(session))
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("sozlash:del:"))
async def handle_delete(callback: CallbackQuery, session: AsyncSession) -> None:
    if not await _staff_callback(callback, session) or not callback.data:
        return
    try:
        guideline_id = int(callback.data.rsplit(":", 1)[1])
    except ValueError:
        await callback.answer()
        return
    removed = await guidelines.deactivate_guideline(session, guideline_id)
    await callback.answer("🗑 O'chirildi" if removed else "Allaqachon o'chirilgan")
    text, kb = _list_view(await guidelines.list_active(session))
    if isinstance(callback.message, Message):
        await callback.message.edit_text(text, reply_markup=kb)

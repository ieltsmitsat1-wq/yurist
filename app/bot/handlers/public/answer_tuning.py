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


async def _answer_and_show(
    message: Message, state: FSMContext, session: AsyncSession, question: str, lang: str
) -> None:
    waiting = await message.answer("⏳ Javob tayyorlanmoqda...")
    try:
        answer, cta = await _generate(session, question, lang)
    except Exception as e:  # noqa: BLE001
        logger.error("Answer tuning generation failed: %s", e)
        await waiting.edit_text("⚠️ Javob tayyorlab bo'lmadi, birozdan keyin qayta urinib ko'ring.")
        return

    await state.set_state(AnswerTuningStates.reviewing)
    await state.update_data(question=question, answer=answer)
    button = CTA_PREVIEW.get(cta)
    footer = f"\n\n<i>Javob ostidagi tugma: {button}</i>" if button else ""
    footer += "\n\n<i>Yoqmasa «✏️ Tuzatish»ni bosing. Yangi savol yozsangiz, uni sinab ko'raman.</i>"
    await waiting.edit_text(
        f"🤖 <b>Mijoz ko'radigan javob:</b>\n\n{html.escape(answer)}{footer}",
        reply_markup=_review_kb(),
    )


@router.message(Command("sozlash"))
async def handle_tuning_entry(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if not message.from_user or not await is_staff(session, message.from_user.id):
        return  # not public: ignore for clients
    await state.set_state(AnswerTuningStates.waiting_question)
    await message.answer(INTRO_TEXT, reply_markup=_menu_kb())


@router.message(AnswerTuningStates.waiting_question, F.text)
@router.message(AnswerTuningStates.reviewing, F.text)
async def handle_test_question(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    lang = "ru" if user and user.language == "ru" else "uz"
    await _answer_and_show(message, state, session, message.text or "", lang)


@router.message(AnswerTuningStates.waiting_instruction, F.text)
async def handle_instruction(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    instruction = (message.text or "").strip()
    if len(instruction) < 3:
        await message.answer("Ko'rsatmani biroz batafsilroq yozing.")
        return
    instruction = instruction[:MAX_INSTRUCTION_CHARS]
    data = await state.get_data()
    question = str(data.get("question", ""))
    sender = message.from_user
    await guidelines.add_guideline(
        session,
        instruction=instruction,
        question=question,
        bot_answer=str(data.get("answer", "")),
        telegram_id=sender.id if sender else None,
        name=sender.full_name if sender else None,
    )
    await message.answer("✅ Ko'rsatma saqlandi. Endi shu ko'rsatma bilan qayta javob beraman:")
    if question:
        lang = "ru" if user and user.language == "ru" else "uz"
        await _answer_and_show(message, state, session, question, lang)
    else:
        await state.set_state(AnswerTuningStates.waiting_question)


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

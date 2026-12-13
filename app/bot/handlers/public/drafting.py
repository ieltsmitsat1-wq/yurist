"""Document drafting section: request -> clarifying questions -> DOCX."""

import io
import logging
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.handlers.public.inquiry import _check_preconditions, _simulate_typing
from app.bot.keyboards.keyboards import MENU_DRAFT, cta_keyboard
from app.bot.menu_sections import MENU_PRE_COURT
from app.bot.states import DocumentDraftStates
from app.db.models.doc_template import DocTemplate
from app.db.models.user import User
from app.db.models.user_document import DIRECTION_RECEIVED
from app.services.ai.legal_drafting import DocumentPlan, LegalDraftingService
from app.services.ai.rag import RAGService
from app.services.ai.speech import SpeechService
from app.services.chat_service import ChatService
from app.services.doc_template_service import DocTemplateService
from app.services.docx_builder import build_docx, docx_paragraphs, fill_docx, safe_filename
from app.services.user_document_service import UserDocumentService
from app.services.user_service import UserService

logger = logging.getLogger(__name__)

router = Router(name="drafting_router")
router.message.filter(F.chat.type == "private")

_drafting: LegalDraftingService | None = None
_rag: RAGService | None = None
_speech: SpeechService | None = None

TEXTS: dict[str, dict[str, str]] = {
    "ask_request": {
        "uz": (
            "📝 <b>Hujjat tayyorlash</b>\n\n"
            "Qanday hujjat kerakligini oddiy so'z bilan yozing yoki ovozli xabar yuboring.\n"
            "Masalan: <i>«Qo'shnim suv toshqini uchun zararni to'lamayapti, sudga da'vo arizasi kerak»</i>"
        ),
        "ru": (
            "📝 <b>Составление документа</b>\n\n"
            "Опишите простыми словами, какой документ нужен, или отправьте голосовое.\n"
            "Например: <i>«Сосед не возмещает ущерб от затопления, нужно исковое заявление»</i>"
        ),
    },
    "planning": {"uz": "⏳ So'rovingizni tahlil qilyapman...", "ru": "⏳ Анализирую запрос..."},
    "questions": {
        "uz": "📋 <b>{title}</b> tayyorlash uchun quyidagilarni bitta xabarda yozing:\n\n{items}\n\n"
        "Bilmagan joyingizni o'tkazib yuboring — hujjatda bo'sh joy qoldiriladi.",
        "ru": "📋 Для документа <b>{title}</b> ответьте одним сообщением:\n\n{items}\n\n"
        "Чего не знаете — пропустите, в документе останется пустое место.",
    },
    "skip": {"uz": "⏭ O'tkazib yuborish", "ru": "⏭ Пропустить"},
    "drafting": {"uz": "✍️ Hujjat tuzilmoqda...", "ru": "✍️ Составляю документ..."},
    "ready": {
        "uz": "✅ <b>{title}</b> tayyor.\n\n[_____] belgilangan joylarni to'ldiring. "
        "Bu AI tayyorlagan loyiha — topshirishdan oldin huquqshunosga ko'rsatish tavsiya etiladi.",
        "ru": "✅ <b>{title}</b> готов.\n\nЗаполните места, отмеченные [_____]. "
        "Это проект, подготовленный ИИ — перед подачей рекомендуем показать юристу.",
    },
    "need_text": {
        "uz": "Iltimos, matn yoki ovozli xabar yuboring.",
        "ru": "Пожалуйста, отправьте текст или голосовое сообщение.",
    },
    "error": {
        "uz": "Hujjatni tayyorlashda xatolik yuz berdi. Birozdan so'ng qayta urinib ko'ring.",
        "ru": "Не удалось подготовить документ. Попробуйте чуть позже.",
    },
    "voice_failed": {
        "uz": "Ovozli xabarni tushunib bo'lmadi. Matn bilan yozing.",
        "ru": "Не удалось распознать голосовое. Напишите текстом.",
    },
    "pre_court_ask": {
        "uz": (
            "✉️ <b>Talabnoma (suddan oldin)</b>\n\n"
            "Sudga borishdan oldin qarshi tomonga rasmiy talabnoma yuborish ko'pincha nizoni "
            "tezroq va arzonroq hal qiladi, keyin sudda ham dalil bo'ladi.\n\n"
            "Kimga, nima uchun va nimani talab qilayotganingizni yozing yoki ovozli xabar yuboring.\n"
            "Masalan: <i>«Do'kon nosoz muzlatgichni almashtirmayapti, pulimni qaytarishini talab qilaman»</i>"
        ),
        "ru": (
            "✉️ <b>Претензия (до суда)</b>\n\n"
            "Официальная претензия другой стороне до суда часто решает спор быстрее и дешевле, "
            "а в суде становится доказательством.\n\n"
            "Напишите или наговорите: кому, за что и что вы требуете.\n"
            "Например: <i>«Магазин не меняет неисправный холодильник, требую вернуть деньги»</i>"
        ),
    },
    "pre_court_note": {
        "uz": (
            "📮 <b>Talabnomani qanday yuborish kerak</b>\n\n"
            "• Qarshi tomon olganini isbotlay oladigan usulda yuboring: buyurtma xat bilan yoki "
            "ikkinchi nusxasiga qabul qilganlik belgisi va sanani qo'ydirib.\n"
            "• Talabnoma nusxasini va yuborilganlik dalilini saqlang.\n"
            "• Talabnomada belgilagan muddat ichida javob kelmasa yoki rad etilsa, da'vo arizasi "
            "bilan sudga murojaat qilishingiz mumkin. Bu bosqichda huquqshunos yordam beradi."
        ),
        "ru": (
            "📮 <b>Как отправить претензию</b>\n\n"
            "• Отправьте так, чтобы можно было доказать получение: заказным письмом или вручите "
            "лично с отметкой о принятии и датой на втором экземпляре.\n"
            "• Сохраните копию претензии и доказательство отправки.\n"
            "• Если в указанный в претензии срок ответа нет или получен отказ, можно обратиться "
            "в суд с иском. На этом этапе поможет юрист."
        ),
    },
    "btn_lawyer": {"uz": "👤 Huquqshunosga murojaat", "ru": "👤 Обратиться к юристу"},
}

# Prepended to the client's text so the planner and drafter make a pre-court claim letter.
PRE_COURT_PREFIX = {
    "uz": (
        "Hujjat turi: talabnoma (pretenziya) — suddan oldin qarshi tomonga yuboriladigan rasmiy xat. "
        "Unda talabni, javob berish muddatini ([_____] kun) va nizoni murosa yo'li bilan hal qilish "
        "taklifini, javob bo'lmasa sudga murojaat qilinishini yozing. Mijozning holati: "
    ),
    "ru": (
        "Тип документа: претензия — официальное досудебное письмо другой стороне. Укажите требование, "
        "срок ответа ([_____] дней), предложение урегулировать спор мирно и что при отсутствии ответа "
        "будет подан иск в суд. Ситуация клиента: "
    ),
}


def tr(key: str, lang: str, **kwargs: str) -> str:
    text = TEXTS[key]["ru" if lang == "ru" else "uz"]
    return text.format(**kwargs) if kwargs else text


def get_drafting_service() -> LegalDraftingService:
    global _drafting
    if _drafting is None:
        _drafting = LegalDraftingService()
    return _drafting


def _get_rag() -> RAGService:
    global _rag
    if _rag is None:
        _rag = RAGService()
    return _rag


async def download_file(bot: Bot, file_id: str) -> bytes:
    buffer = io.BytesIO()
    file_info = await bot.get_file(file_id)
    if file_info.file_path:
        await bot.download_file(file_info.file_path, destination=buffer)
    return buffer.getvalue()


async def transcribe_voice(bot: Bot, file_id: str, lang: str) -> str:
    """Download a Telegram voice note and return its transcript ("" on failure)."""
    global _speech
    if _speech is None:
        _speech = SpeechService()
    with NamedTemporaryFile(suffix=".ogg", delete=False) as temp_file:
        temp_path = Path(temp_file.name)
    try:
        temp_path.write_bytes(await download_file(bot, file_id))
        return (await _speech.transcribe_audio(temp_path, language=lang)).strip()
    except Exception as e:  # noqa: BLE001
        logger.warning("Voice transcription failed: %s", e)
        return ""
    finally:
        temp_path.unlink(missing_ok=True)


async def legal_context(query: str, session: AsyncSession) -> str:
    try:
        return await _get_rag().search_relevant_laws(query, session=session, limit=3)
    except Exception as e:  # noqa: BLE001
        logger.warning("RAG search failed for drafting: %s", e)
        return ""


async def message_text(message: Message, bot: Bot, lang: str) -> str | None:
    """Text of a text or voice message; None if it carries neither."""
    if message.text:
        return message.text.strip()
    if message.voice:
        await bot.send_chat_action(chat_id=message.chat.id, action="typing")
        transcript = await transcribe_voice(bot, message.voice.file_id, lang)
        if not transcript:
            await message.answer(tr("voice_failed", lang))
        return transcript or ""
    return None


def _skip_kb(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=tr("skip", lang), callback_data="draft:skip")]]
    )


async def start_drafting(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None
) -> None:
    lang = user.language if user else "uz"
    if not await _check_preconditions(message, user, session=session):
        return
    await state.set_data({})
    await state.set_state(DocumentDraftStates.waiting_request)
    await message.answer(tr("ask_request", lang))


@router.message(Command("hujjat"))
@router.message(F.text.in_(set(MENU_DRAFT.values())))
async def handle_draft_entry(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    await start_drafting(message, state, session, user)


@router.message(Command("talabnoma"))
@router.message(F.text.in_(set(MENU_PRE_COURT.values())))
async def handle_pre_court_entry(
    message: Message, state: FSMContext, session: AsyncSession, user: User | None = None
) -> None:
    """Pre-court claim letter: the same drafting flow with a fixed document type."""
    lang = "ru" if user and user.language == "ru" else "uz"
    if not await _check_preconditions(message, user, session=session):
        return
    await state.set_data({"request_prefix": PRE_COURT_PREFIX[lang], "after_note": tr("pre_court_note", lang)})
    await state.set_state(DocumentDraftStates.waiting_request)
    await message.answer(tr("pre_court_ask", lang))


async def plan_and_ask(
    message: Message, state: FSMContext, bot: Bot, user: User, request: str, session: AsyncSession
) -> DocumentPlan:
    """Plan the document (picking a matching admin template, if any) and ask the clarifying questions."""
    lang = user.language
    await message.answer(tr("planning", lang))
    await bot.send_chat_action(chat_id=message.chat.id, action="typing")
    templates = {t.id: t.localized(lang)[1] for t in await DocTemplateService.list_active(session)}
    plan = await get_drafting_service().plan_document(request, lang, templates=templates)
    await state.update_data(
        request=request,
        doc_type=plan.doc_type,
        title=plan.title,
        questions=plan.questions,
        template_id=plan.template_id,
    )
    await state.set_state(DocumentDraftStates.waiting_answers)
    if plan.questions:
        items = "\n".join(f"{i}. {q}" for i, q in enumerate(plan.questions, 1))
        await message.answer(
            tr("questions", lang, title=plan.title, items=items), reply_markup=_skip_kb(lang)
        )
    return plan


@router.message(DocumentDraftStates.waiting_request, F.text | F.voice)
async def handle_draft_request(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
    user: User | None = None,
) -> None:
    if not user:
        return
    lang = user.language
    request = await message_text(message, bot, lang)
    if not request:
        return
    prefix = str((await state.get_data()).get("request_prefix") or "")
    try:
        plan = await plan_and_ask(message, state, bot, user, prefix + request, session)
    except Exception as e:  # noqa: BLE001
        logger.error("Document planning failed: %s", e)
        await state.clear()
        await message.answer(tr("error", lang))
        return
    if not plan.questions:
        await finish_drafting(message, state, session, bot, user, answers="")


@router.message(DocumentDraftStates.waiting_answers, F.text | F.voice)
async def handle_draft_answers(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
    user: User | None = None,
) -> None:
    if not user:
        return
    answers = await message_text(message, bot, user.language)
    if answers is None:
        return
    await finish_drafting(message, state, session, bot, user, answers=answers)


@router.message(DocumentDraftStates.waiting_request)
@router.message(DocumentDraftStates.waiting_answers)
async def handle_draft_unsupported(message: Message, user: User | None = None) -> None:
    await message.answer(tr("need_text", user.language if user else "uz"))


@router.callback_query(F.data == "draft:skip", DocumentDraftStates.waiting_answers)
async def handle_draft_skip(
    callback: CallbackQuery,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
    user: User | None = None,
) -> None:
    await callback.answer()
    if not user or not isinstance(callback.message, Message):
        return
    await callback.message.edit_reply_markup(reply_markup=None)
    await finish_drafting(callback.message, state, session, bot, user, answers="")


async def _draft_file(
    session: AsyncSession,
    data: dict[str, Any],
    plan: DocumentPlan,
    request: str,
    answers: str,
    lang: str,
    context: str,
) -> tuple[str, bytes]:
    """(title, DOCX bytes): the matched sample's own .docx filled in place, else a drafted document."""
    service = get_drafting_service()
    template = await session.get(DocTemplate, data["template_id"]) if data.get("template_id") else None
    if template is None or not template.is_active:
        template = None
    elif (template.file_name or "").lower().endswith(".docx"):
        original = await DocTemplateService.file_data(session, template.id)
        if original:
            edits = await service.fill_template(docx_paragraphs(original), request, answers, legal_context=context)
            return template.localized(lang)[1], fill_docx(original, edits)
    sample = template.localized(lang)[2] if template else ""
    drafted = await service.draft_document(plan, request, answers, lang, legal_context=context, sample=sample)
    return drafted.title, build_docx(drafted.title, drafted.body)


async def finish_drafting(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    bot: Bot,
    user: User,
    answers: str,
) -> None:
    """Draft the document, send it as DOCX and store it in the user's documents."""
    lang = user.language
    data = await state.get_data()
    await state.clear()
    request = str(data.get("request") or "")
    plan = DocumentPlan(
        doc_type=str(data.get("doc_type") or ""),
        title=str(data.get("title") or ""),
        questions=list(data.get("questions") or []),
    )
    await message.answer(tr("drafting", lang))
    await _simulate_typing(bot, message.chat.id, duration=1.0)
    try:
        context = await legal_context(f"{plan.doc_type}. {request}", session)
        title, content = await _draft_file(session, data, plan, request, answers, lang, context)
        file_name = safe_filename(title)
        await bot.send_chat_action(chat_id=message.chat.id, action="upload_document")
        sent = await message.answer_document(
            BufferedInputFile(content, filename=file_name),
            caption=tr("ready", lang, title=title),
            reply_markup=cta_keyboard("claim", lang),
        )
    except Exception as e:  # noqa: BLE001
        logger.error("Document drafting failed: %s", e)
        await message.answer(tr("error", lang))
        return
    if data.get("after_note"):
        lawyer_kb = InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text=tr("btn_lawyer", lang), callback_data="lreq:start")]]
        )
        await message.answer(str(data["after_note"]), reply_markup=lawyer_kb)

    if sent.document:
        await UserDocumentService.save(
            session,
            user_id=user.id,
            direction=DIRECTION_RECEIVED,
            kind="generated",
            title=title,
            file_name=file_name,
            telegram_file_id=sent.document.file_id,
        )
    await UserService.decrement_question(session, user)
    await ChatService.log_message(
        session=session,
        user_id=user.id,
        telegram_id=user.telegram_id,
        sender_type="bot",
        text=f"📝 Hujjat tayyorlandi: {title}",
        message_type="document",
    )

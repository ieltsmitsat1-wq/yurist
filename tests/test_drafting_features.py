"""Tests for document drafting, fines, 'my documents' and FSM reset."""

import io
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Chat, Message
from aiogram.types import User as TgUser
from docx import Document

from app.bot.keyboards.keyboards import MAIN_MENU_TEXTS, MENU_DRAFT, MENU_FINES, MENU_MY_DOCS
from app.bot.middlewares.state_reset_middleware import StateResetMiddleware, is_section_switch
from app.bot.states import DocumentDraftStates, FineStates
from app.services.ai.legal_drafting import (
    MAX_QUESTIONS,
    DocumentPlan,
    LegalDraftingService,
    parse_draft,
    parse_plan,
)
from app.services.docx_builder import build_docx, safe_filename


def _state() -> FSMContext:
    return FSMContext(
        storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=10, user_id=10)
    )


def _message(text: str) -> Message:
    return Message(
        message_id=1,
        date=datetime(2026, 1, 1, tzinfo=UTC),
        chat=Chat(id=10, type="private"),
        from_user=TgUser(id=10, is_bot=False, first_name="Ali"),
        text=text,
    )


def _user(lang: str = "uz") -> MagicMock:
    user = MagicMock()
    user.id = 7
    user.telegram_id = 10
    user.language = lang
    user.phone_number = "+998901234567"
    return user


# --- docx builder ---------------------------------------------------------


def test_build_docx_title_and_paragraphs() -> None:
    data = build_docx("Da'vo arizasi", "Kimga: sud\nKimdan: [_____]\n\nSo'rov matni")
    doc = Document(io.BytesIO(data))
    texts = [p.text for p in doc.paragraphs]
    assert texts[0] == "DA'VO ARIZASI"
    assert doc.paragraphs[0].runs[0].bold is True
    assert "Kimdan: [_____]" in texts[1]
    assert texts[2] == "So'rov matni"


def test_fill_docx_keeps_layout_replaces_and_removes() -> None:
    from docx.enum.text import WD_ALIGN_PARAGRAPH

    from app.services.ai.legal_drafting import parse_edits
    from app.services.docx_builder import docx_paragraphs, fill_docx

    doc = Document()
    head = doc.add_paragraph("DA'VO ARIZASI")
    head.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = doc.add_paragraph("Da'vogar: ")
    p.add_run("[F.I.Sh.]").bold = True
    doc.add_paragraph("(F.I.Sh. to'liq ko'rsatiladi)")
    buf = io.BytesIO()
    doc.save(buf)
    original = buf.getvalue()

    assert docx_paragraphs(original) == ["DA'VO ARIZASI", "Da'vogar: [F.I.Sh.]", "(F.I.Sh. to'liq ko'rsatiladi)"]
    edits = parse_edits('{"edits": {"1": "Da\'vogar: Ali Valiyev", "2": "", "9": "x", "a": "y"}}', 3)
    assert edits == {1: "Da'vogar: Ali Valiyev", 2: ""}
    filled = Document(io.BytesIO(fill_docx(original, edits)))
    assert [p.text for p in filled.paragraphs] == ["DA'VO ARIZASI", "Da'vogar: Ali Valiyev"]
    assert filled.paragraphs[0].alignment == WD_ALIGN_PARAGRAPH.CENTER


def test_safe_filename() -> None:
    assert safe_filename("Da'vo arizasi / sud") == "Davo_arizasi_sud.docx"
    assert safe_filename("???") == "hujjat.docx"
    assert len(safe_filename("a" * 200)) == 60 + len(".docx")


# --- drafting JSON parsing -----------------------------------------------


def test_parse_plan_fenced_json_and_limit() -> None:
    questions = [f"Savol {i}" for i in range(8)]
    raw = (
        '```json\n{"doc_type": "claim", "title": "Da\'vo arizasi", "questions": '
        + str(questions).replace("'", '"')
        + "}\n```"
    )
    plan = parse_plan(raw, "Ariza")
    assert plan.title == "Da'vo arizasi"
    assert plan.doc_type == "claim"
    assert len(plan.questions) == MAX_QUESTIONS


def test_parse_plan_template_id_only_from_offered_ids() -> None:
    assert parse_plan('{"title": "A", "template_id": 3}', "Ariza", {3, 4}).template_id == 3
    assert parse_plan('{"title": "A", "template_id": 9}', "Ariza", {3, 4}).template_id is None
    assert parse_plan('{"title": "A", "template_id": true}', "Ariza", {1}).template_id is None
    assert parse_plan('{"title": "A", "template_id": 3}', "Ariza").template_id is None


@pytest.mark.asyncio
async def test_plan_offers_templates_and_draft_uses_sample() -> None:
    llm = MagicMock()
    llm.generate_plain = AsyncMock(return_value='{"title": "Aliment", "template_id": 5}')
    service = LegalDraftingService(llm=llm)
    plan = await service.plan_document("aliment kerak", "uz", templates={5: "Aliment undirish arizasi"})
    assert plan.template_id == 5
    assert "5: Aliment undirish arizasi" in llm.generate_plain.call_args.kwargs["prompt"]
    await service.draft_document(plan, "so'rov", "javob", "uz", sample="Namuna matni")
    assert "<sample>\nNamuna matni\n</sample>" in llm.generate_plain.call_args.kwargs["prompt"]


def test_parse_plan_garbage_falls_back() -> None:
    plan = parse_plan("kechirasiz, tushunmadim", "Ariza")
    assert plan.title == "Ariza"
    assert plan.questions == []


def test_parse_draft_json_and_plain_text() -> None:
    drafted = parse_draft('{"title": "Shikoyat", "body": "Matn"}', "Ariza")
    assert (drafted.title, drafted.body) == ("Shikoyat", "Matn")
    plain = parse_draft("```\nOddiy matn\n```", "Ariza")
    assert plain.title == "Ariza"
    assert plain.body == "Oddiy matn"


@pytest.mark.asyncio
async def test_draft_document_passes_legal_context_and_guards() -> None:
    llm = MagicMock()
    llm.generate_plain = AsyncMock(return_value='{"title": "Ariza", "body": "Matn"}')
    service = LegalDraftingService(llm=llm)
    plan = DocumentPlan(doc_type="ariza", title="Ariza", questions=[])
    await service.draft_document(plan, "so'rov", "javob", "uz", legal_context="FK 1-modda")
    kwargs = llm.generate_plain.call_args.kwargs
    assert "<legal_context>" in kwargs["prompt"]
    assert "<client_answers>" in kwargs["prompt"]
    assert "O'YLAB TOPMANG" in kwargs["system_instruction"]


@pytest.mark.asyncio
async def test_analyze_fine_without_context_has_no_legal_block() -> None:
    llm = MagicMock()
    llm.generate_plain = AsyncMock(return_value="  Xulosa  ")
    service = LegalDraftingService(llm=llm)
    result = await service.analyze_fine("Jarima 1 BHM", "ru")
    assert result == "Xulosa"
    kwargs = llm.generate_plain.call_args.kwargs
    assert "<legal_context>" not in kwargs["prompt"]
    assert "Цифры не выдумывайте" in kwargs["system_instruction"]


# --- FSM reset ------------------------------------------------------------


def test_menu_texts_and_section_switch() -> None:
    for texts in (MENU_DRAFT, MENU_FINES, MENU_MY_DOCS):
        assert set(texts.values()) <= MAIN_MENU_TEXTS
    assert is_section_switch("/start")
    assert is_section_switch("🚦 Jarimalar")
    assert not is_section_switch("Qo'shnim suv toshqini qildi")
    assert not is_section_switch(None)


@pytest.mark.asyncio
async def test_state_reset_middleware_clears_on_menu_button() -> None:
    state = _state()
    await state.set_state(FineStates.waiting_input)
    handler = AsyncMock(return_value="ok")
    data = {"state": state, "raw_state": FineStates.waiting_input.state}
    result = await StateResetMiddleware()(handler, _message("📄 Ariza namunalari"), data)
    assert result == "ok"
    assert await state.get_state() is None
    assert data["raw_state"] is None  # else the old state's handlers still catch the button


@pytest.mark.asyncio
async def test_state_reset_middleware_keeps_state_for_free_text() -> None:
    state = _state()
    await state.set_state(DocumentDraftStates.waiting_request)
    handler = AsyncMock()
    await StateResetMiddleware()(handler, _message("Ijara shartnomasi kerak"), {"state": state})
    assert await state.get_state() == DocumentDraftStates.waiting_request.state
    handler.assert_awaited_once()


# --- handlers -------------------------------------------------------------


@pytest.mark.asyncio
async def test_draft_entry_unverified_user_asks_phone_and_sets_no_state() -> None:
    from app.bot.handlers.public.drafting import handle_draft_entry

    message = MagicMock()
    message.chat.type = "private"
    message.answer = AsyncMock()
    user = _user()
    user.phone_number = None
    user.role = "client"
    state = _state()
    with (
        patch("app.bot.handlers.public.inquiry.UserService.is_lawyer", return_value=False),
        patch(
            "app.bot.handlers.public.inquiry.AccessService.is_staff",
            AsyncMock(return_value=False),
        ),
        patch("app.bot.handlers.public.inquiry.ChatService.log_message", AsyncMock()),
    ):
        await handle_draft_entry(message, state, AsyncMock(), user=user)
    assert "telefon" in message.answer.call_args[0][0].lower()
    assert await state.get_state() is None


@pytest.mark.asyncio
async def test_draft_entry_verified_user_enters_state() -> None:
    from app.bot.handlers.public.drafting import handle_draft_entry

    message = MagicMock()
    message.chat.type = "private"
    message.answer = AsyncMock()
    state = _state()
    with patch(
        "app.bot.handlers.public.drafting._check_preconditions", AsyncMock(return_value=True)
    ):
        await handle_draft_entry(message, state, AsyncMock(), user=_user())
    assert await state.get_state() == DocumentDraftStates.waiting_request.state
    assert "Hujjat tayyorlash" in message.answer.call_args[0][0]


@pytest.mark.asyncio
async def test_full_drafting_flow_sends_docx_and_saves() -> None:
    from app.bot.handlers.public import drafting

    service = MagicMock()
    service.plan_document = AsyncMock(
        return_value=DocumentPlan(doc_type="ariza", title="Ariza", questions=["Ismingiz?"])
    )
    service.draft_document = AsyncMock(
        return_value=MagicMock(title="Ariza", body="Kimga: [_____]\n\nMatn")
    )
    state = _state()
    await state.set_state(DocumentDraftStates.waiting_request)
    bot = MagicMock()
    bot.send_chat_action = AsyncMock()
    session = AsyncMock()
    user = _user()

    request_msg = MagicMock()
    request_msg.text = "Ishdan bo'shatishga e'tiroz arizasi kerak"
    request_msg.voice = None
    request_msg.chat.id = 10
    request_msg.answer = AsyncMock()

    sent = MagicMock()
    sent.document.file_id = "FILE123"
    answers_msg = MagicMock()
    answers_msg.text = "Ali Valiyev"
    answers_msg.voice = None
    answers_msg.chat.id = 10
    answers_msg.answer = AsyncMock()
    answers_msg.answer_document = AsyncMock(return_value=sent)

    with (
        patch.object(drafting, "get_drafting_service", return_value=service),
        patch.object(drafting.DocTemplateService, "list_active", AsyncMock(return_value=[])),
        patch.object(drafting, "legal_context", AsyncMock(return_value="")),
        patch.object(drafting, "_simulate_typing", AsyncMock()),
        patch.object(drafting.UserDocumentService, "save", AsyncMock()) as save,
        patch.object(drafting.UserService, "decrement_question", AsyncMock()) as dec,
        patch.object(drafting.ChatService, "log_message", AsyncMock()),
    ):
        await drafting.handle_draft_request(request_msg, state, session, bot, user=user)
        assert await state.get_state() == DocumentDraftStates.waiting_answers.state
        assert "Ismingiz?" in request_msg.answer.call_args[0][0]

        await drafting.handle_draft_answers(answers_msg, state, session, bot, user=user)

    assert await state.get_state() is None
    document = answers_msg.answer_document.call_args[0][0]
    assert document.filename == "Ariza.docx"
    assert service.draft_document.call_args[0][2] == "Ali Valiyev"
    assert save.call_args.kwargs["telegram_file_id"] == "FILE123"
    assert save.call_args.kwargs["direction"] == "received"
    dec.assert_awaited_once()


@pytest.mark.asyncio
async def test_fine_text_analysis_keeps_data_for_complaint() -> None:
    from app.bot.handlers.public import fines

    service = MagicMock()
    service.analyze_fine = AsyncMock(return_value="1) Holat ...")
    state = _state()
    await state.set_state(FineStates.waiting_input)
    message = MagicMock()
    message.photo = None
    message.document = None
    message.voice = None
    message.text = "Tezlikni oshirganim uchun jarima keldi"
    message.chat.id = 10
    message.answer = AsyncMock()
    bot = MagicMock()
    bot.send_chat_action = AsyncMock()

    with (
        patch.object(fines, "get_drafting_service", return_value=service),
        patch.object(fines, "legal_context", AsyncMock(return_value="")),
        patch.object(fines.UserService, "decrement_question", AsyncMock()),
        patch.object(fines.ChatService, "log_message", AsyncMock()),
    ):
        await fines.handle_fine_input(message, state, AsyncMock(), bot, user=_user())

    assert await state.get_state() is None
    assert (await state.get_data())["fine_text"].startswith("Tezlikni")
    kb = message.answer.call_args.kwargs["reply_markup"]
    assert kb.inline_keyboard[0][0].callback_data == "fine:complaint"


@pytest.mark.asyncio
async def test_my_documents_summary_counts() -> None:
    from app.bot.handlers.public import my_documents

    message = MagicMock()
    message.answer = AsyncMock()
    with patch.object(
        my_documents.UserDocumentService,
        "count_by_direction",
        AsyncMock(return_value={"sent": 2}),
    ):
        await my_documents.handle_my_documents(message, AsyncMock(), user=_user())
    text = message.answer.call_args[0][0]
    assert "Yuborilgan: <b>2</b>" in text
    assert "Qabul qilingan: <b>0</b>" in text


@pytest.mark.asyncio
async def test_my_document_resend_rejects_foreign_id() -> None:
    from app.bot.handlers.public import my_documents

    callback = MagicMock()
    callback.data = "mydoc:55"
    callback.answer = AsyncMock()
    callback.message = MagicMock(spec=Message)
    callback.message.answer = AsyncMock()
    with patch.object(
        my_documents.UserDocumentService, "get_for_user", AsyncMock(return_value=None)
    ) as get_for_user:
        await my_documents.handle_my_document_resend(callback, AsyncMock(), user=_user())
    assert get_for_user.call_args[0][1:] == (7, 55)
    assert "topilmadi" in callback.message.answer.call_args[0][0]


async def test_pre_court_claim_flow_prefixes_request_and_sends_note() -> None:
    from app.bot.handlers.public import drafting

    service = MagicMock()
    service.plan_document = AsyncMock(return_value=DocumentPlan(doc_type="talabnoma", title="Talabnoma"))
    service.draft_document = AsyncMock(return_value=MagicMock(title="Talabnoma", body="Matn"))
    state = _state()
    bot = MagicMock()
    bot.send_chat_action = AsyncMock()
    user = _user()

    entry_msg = MagicMock()
    entry_msg.answer = AsyncMock()
    sent = MagicMock()
    sent.document.file_id = "F1"
    request_msg = MagicMock()
    request_msg.text = "Do'kon pulimni qaytarmayapti"
    request_msg.voice = None
    request_msg.chat.id = 10
    request_msg.answer = AsyncMock()
    request_msg.answer_document = AsyncMock(return_value=sent)

    with (
        patch.object(drafting, "_check_preconditions", AsyncMock(return_value=True)),
        patch.object(drafting, "get_drafting_service", return_value=service),
        patch.object(drafting.DocTemplateService, "list_active", AsyncMock(return_value=[])),
        patch.object(drafting, "legal_context", AsyncMock(return_value="")),
        patch.object(drafting, "_simulate_typing", AsyncMock()),
        patch.object(drafting.UserDocumentService, "save", AsyncMock()),
        patch.object(drafting.UserService, "decrement_question", AsyncMock()),
        patch.object(drafting.ChatService, "log_message", AsyncMock()),
    ):
        await drafting.handle_pre_court_entry(entry_msg, state, AsyncMock(), user=user)
        assert await state.get_state() == DocumentDraftStates.waiting_request.state
        await drafting.handle_draft_request(request_msg, state, AsyncMock(), bot, user=user)

    request = service.plan_document.call_args[0][0]
    assert request.startswith(drafting.PRE_COURT_PREFIX["uz"])
    assert request.endswith("Do'kon pulimni qaytarmayapti")
    note, kwargs = request_msg.answer.call_args[0][0], request_msg.answer.call_args.kwargs
    assert "Talabnomani qanday yuborish" in note
    assert kwargs["reply_markup"].inline_keyboard[0][0].callback_data == "lreq:start"
    assert await state.get_state() is None


async def test_plain_drafting_drops_leftover_pre_court_data() -> None:
    from app.bot.handlers.public import drafting

    state = _state()
    await state.set_data({"request_prefix": "x", "after_note": "y"})
    msg = MagicMock()
    msg.answer = AsyncMock()
    with patch.object(drafting, "_check_preconditions", AsyncMock(return_value=True)):
        await drafting.start_drafting(msg, state, AsyncMock(), _user())
    assert await state.get_data() == {}

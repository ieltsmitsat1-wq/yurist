"""Tests for TZ F5 (lawyer requests) and F6.1–F6.3 (lawyer AI tools)."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.bot.states import LawyerRequestStates, LawyerToolStates
from app.db.base import Base
from app.db.models.lawyer_request import STATUS_ACCEPTED, STATUS_NEW, LawyerRequest
from app.db.models.user import User
from app.services.ai.lawyer_tools import (
    MAX_MATERIAL_CHARS,
    MODE_CASE,
    MODE_COUNTER,
    LawyerToolsService,
    build_prompt,
)
from app.services.lawyer_request_service import (
    LawyerRequestService,
    decode_attachments,
    encode_attachments,
    is_off_hours,
    parse_working_hours,
)
from app.services.user_document_service import UserDocumentService


@pytest_asyncio.fixture
async def db() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


async def _db_user(session: AsyncSession) -> User:
    user = User(telegram_id=5001, full_name="Ali <Valiyev>", phone_number="+998901112233")
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


def _state() -> FSMContext:
    return FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=10, user_id=10))


def _client(lang: str = "uz") -> MagicMock:
    user = MagicMock()
    user.id = 1
    user.telegram_id = 10
    user.language = lang
    user.phone_number = "+998901234567"
    return user


# --- service helpers ---------------------------------------------------------


def test_attachments_roundtrip() -> None:
    items = [("photo", "AAA"), ("document", "BBB:with:colons")]
    assert decode_attachments(encode_attachments(items)) == items
    assert decode_attachments("junk\nvideo:x") == []


def test_working_hours_parsing_and_off_hours() -> None:
    assert parse_working_hours("Du–Sh 09:00 - 18:00") is not None
    assert parse_working_hours("kelishuv bo'yicha") is None
    # 2026-12-08 is a Tuesday; 05:00 UTC = 10:00 Tashkent
    assert is_off_hours("09:00-18:00", datetime(2026, 12, 8, 5, 0, tzinfo=UTC)) is False
    assert is_off_hours("09:00-18:00", datetime(2026, 12, 8, 15, 0, tzinfo=UTC)) is True
    # Sunday
    assert is_off_hours("09:00-18:00", datetime(2026, 12, 13, 5, 0, tzinfo=UTC)) is True
    assert is_off_hours("har doim", datetime(2026, 12, 8, 15, 0, tzinfo=UTC)) is False


@pytest.mark.asyncio
async def test_request_service_create_and_status(db: AsyncSession) -> None:
    user = await _db_user(db)
    request = await LawyerRequestService.create(
        db, user.id, "Samarqand", "Ish mazmuni", "📅 Ertaga", [("photo", "F1")]
    )
    assert request.status == STATUS_NEW
    await LawyerRequestService.set_status(db, request, STATUS_ACCEPTED, handled_by="Iqboljon")
    loaded = await LawyerRequestService.get(db, request.id)
    assert loaded is not None and loaded.status == STATUS_ACCEPTED
    assert loaded.handled_by == "Iqboljon"
    assert len(await LawyerRequestService.list_recent(db, status=STATUS_ACCEPTED)) == 1
    with pytest.raises(ValueError):
        await LawyerRequestService.set_status(db, request, "bogus", None)


@pytest.mark.asyncio
async def test_user_document_service_isolation(db: AsyncSession) -> None:
    user = await _db_user(db)
    doc = await UserDocumentService.save(db, user.id, "received", "generated", "Ariza", "a.docx", "F")
    assert (await UserDocumentService.count_by_direction(db, user.id)) == {"received": 1}
    assert await UserDocumentService.get_for_user(db, user.id, doc.id) is not None
    assert await UserDocumentService.get_for_user(db, user.id + 1, doc.id) is None


# --- F5 handlers --------------------------------------------------------------


@pytest.mark.asyncio
async def test_request_entry_requires_phone() -> None:
    from app.bot.handlers.public.lawyer_request import handle_request_entry

    message = MagicMock()
    message.answer = AsyncMock()
    user = _client()
    user.phone_number = None
    state = _state()
    await handle_request_entry(message, state, user=user)
    assert await state.get_state() is None
    assert "telefon" in message.answer.call_args[0][0].lower()


@pytest.mark.asyncio
async def test_request_summary_collects_text_and_files() -> None:
    from app.bot.handlers.public.lawyer_request import handle_summary_part

    state = _state()
    await state.set_state(LawyerRequestStates.waiting_summary)
    await state.update_data(region="Andijon", parts=[], attachments=[])

    text_msg = MagicMock()
    text_msg.photo = None
    text_msg.document = None
    text_msg.voice = None
    text_msg.text = "Ishdan noqonuniy bo'shatildim"
    text_msg.answer = AsyncMock()
    await handle_summary_part(text_msg, state, MagicMock(), user=_client())

    photo_msg = MagicMock()
    photo_msg.photo = [MagicMock(file_id="small"), MagicMock(file_id="big")]
    photo_msg.document = None
    photo_msg.voice = None
    photo_msg.text = None
    photo_msg.caption = None
    photo_msg.answer = AsyncMock()
    await handle_summary_part(photo_msg, state, MagicMock(), user=_client())

    data = await state.get_data()
    assert data["parts"] == ["Ishdan noqonuniy bo'shatildim"]
    assert data["attachments"] == [["photo", "big"]]
    assert photo_msg.answer.call_args.kwargs["reply_markup"].inline_keyboard[0][0].callback_data == "lreq:next"


@pytest.mark.asyncio
async def test_request_submit_creates_and_delivers(db: AsyncSession) -> None:
    from app.bot.handlers.public import lawyer_request as lr

    user = await _db_user(db)
    state = _state()
    await state.set_state(LawyerRequestStates.waiting_contact_time)
    await state.update_data(region="Buxoro", parts=["Qarz masalasi"], attachments=[["document", "D1"]])

    callback = MagicMock()
    callback.data = "lreq_time:2"
    callback.answer = AsyncMock()
    callback.message = MagicMock(spec=Message)
    callback.message.answer = AsyncMock()
    callback.message.edit_reply_markup = AsyncMock()
    bot = MagicMock()
    bot.send_message = AsyncMock()
    bot.send_document = AsyncMock()
    org = MagicMock(working_hours="kelishuv bo'yicha")

    with (
        patch.object(lr, "staff_chat_ids", AsyncMock(return_value=[-100500])),
        patch.object(lr.OrgSettingsService, "get_settings", AsyncMock(return_value=org)),
    ):
        await lr.handle_contact_time(callback, state, db, bot, user=user)

    assert await state.get_state() is None
    requests = await LawyerRequestService.list_recent(db)
    assert len(requests) == 1 and requests[0].contact_time == "📞 Telefon orqali · 📅 Ertaga"
    card = bot.send_message.call_args.kwargs["text"]
    assert "Ali &lt;Valiyev&gt;" in card  # client data is HTML-escaped
    assert "Qarz masalasi" in card
    assert bot.send_message.call_args.kwargs["reply_markup"].inline_keyboard[0][0].callback_data == (
        f"lreq:acc:{requests[0].id}"
    )
    bot.send_document.assert_awaited_once()
    assert f"№{requests[0].id}" in callback.message.answer.call_args[0][0]
    assert callback.message.answer.call_args.kwargs["reply_markup"] is None  # no paid service in catalog


@pytest.mark.asyncio
async def test_request_submit_offers_payment_with_sheet_price(db: AsyncSession) -> None:
    from app.bot.handlers.public import lawyer_request as lr
    from app.db.models.service import Service

    user = await _db_user(db)
    paid = Service(title_uz="Telefon orqali konsultatsiya", title_ru="Tel", price="110 000", service_type="sheet")
    db.add(paid)
    await db.commit()
    state = _state()
    await state.set_state(LawyerRequestStates.waiting_contact_time)
    await state.update_data(region="Buxoro", parts=["Qarz masalasi"], attachments=[])

    callback = MagicMock()
    callback.data = "lreq_time:0"
    callback.answer = AsyncMock()
    callback.message = MagicMock(spec=Message)
    callback.message.answer = AsyncMock()
    callback.message.edit_reply_markup = AsyncMock()
    bot = MagicMock()
    bot.send_message = AsyncMock()
    org = MagicMock(working_hours="kelishuv bo'yicha")

    with (
        patch.object(lr, "staff_chat_ids", AsyncMock(return_value=[-100500])),
        patch.object(lr.OrgSettingsService, "get_settings", AsyncMock(return_value=org)),
    ):
        await lr.handle_contact_time(callback, state, db, bot, user=user)

    assert "110 000" in bot.send_message.call_args.kwargs["text"]
    reply = callback.message.answer.call_args
    assert "110 000" in reply[0][0]
    assert reply.kwargs["reply_markup"].inline_keyboard[0][0].callback_data == f"pay_p2p:{paid.id}"


@pytest.mark.asyncio
async def test_office_visit_offered_only_in_office_regions() -> None:
    from app.bot.handlers.public import lawyer_request as lr

    for region, asks in (("Namangan", True), ("Toshkent shahri", True), ("Buxoro", False)):
        state = _state()
        message = MagicMock(spec=Message)
        message.answer = AsyncMock()
        await lr.after_region(message, state, "uz", lr.REGIONS["uz"].index(region))
        expected = LawyerRequestStates.waiting_format if asks else LawyerRequestStates.waiting_summary
        assert await state.get_state() == expected.state, region
        assert (await state.get_data())["visit"] == "phone"  # the default until the client picks
        kb = message.answer.call_args.kwargs.get("reply_markup")
        if asks:
            assert [r[0].callback_data for r in kb.inline_keyboard] == ["lreq_fmt:phone", "lreq_fmt:office"]


@pytest.mark.asyncio
async def test_office_request_charges_office_price(db: AsyncSession) -> None:
    from app.bot.handlers.public import lawyer_request as lr
    from app.db.models.service import Service

    user = await _db_user(db)
    phone = Service(title_uz="Telefon orqali konsultatsiya", title_ru="Tel", price="110 000", service_type="sheet")
    office = Service(title_uz="Ofisda konsultatsiya", title_ru="Офис", price="300 000", service_type="sheet")
    db.add_all([phone, office])
    await db.commit()
    state = _state()
    await state.set_state(LawyerRequestStates.waiting_contact_time)
    await state.update_data(region="Namangan", visit="office", parts=["Uy masalasi"], attachments=[])

    callback = MagicMock()
    callback.data = "lreq_time:1"
    callback.answer = AsyncMock()
    callback.message = MagicMock(spec=Message)
    callback.message.answer = AsyncMock()
    callback.message.edit_reply_markup = AsyncMock()
    bot = MagicMock()
    bot.send_message = AsyncMock()
    org = MagicMock(working_hours="kelishuv bo'yicha")

    with (
        patch.object(lr, "staff_chat_ids", AsyncMock(return_value=[-100500])),
        patch.object(lr.OrgSettingsService, "get_settings", AsyncMock(return_value=org)),
    ):
        await lr.handle_contact_time(callback, state, db, bot, user=user)

    card = bot.send_message.call_args.kwargs["text"]
    assert "🏢 Ofisga tashrif" in card and "300 000" in card
    reply = callback.message.answer.call_args
    assert reply.kwargs["reply_markup"].inline_keyboard[0][0].callback_data == f"pay_p2p:{office.id}"


@pytest.mark.asyncio
async def test_staff_action_rejects_non_staff(db: AsyncSession) -> None:
    from app.bot.handlers.public import lawyer_request as lr

    callback = MagicMock()
    callback.data = "lreq:acc:1"
    callback.from_user.id = 999
    callback.answer = AsyncMock()
    with patch.object(lr, "is_staff", AsyncMock(return_value=False)):
        await lr.handle_staff_action(callback, db, MagicMock())
    assert callback.answer.call_args.kwargs["show_alert"] is True


@pytest.mark.asyncio
async def test_staff_accept_notifies_client(db: AsyncSession) -> None:
    from app.bot.handlers.public import lawyer_request as lr

    user = await _db_user(db)
    request = await LawyerRequestService.create(db, user.id, "Navoiy", "Ish", "📞 Hozir")
    callback = MagicMock()
    callback.data = f"lreq:acc:{request.id}"
    callback.from_user.id = 77
    callback.from_user.full_name = "Iqboljon Alijonov"
    callback.answer = AsyncMock()
    callback.message = MagicMock(spec=Message)
    callback.message.text = "card"
    callback.message.html_text = "card"
    callback.message.edit_text = AsyncMock()
    bot = MagicMock()
    bot.send_message = AsyncMock()

    with patch.object(lr, "is_staff", AsyncMock(return_value=True)):
        await lr.handle_staff_action(callback, db, bot)

    refreshed: LawyerRequest | None = await LawyerRequestService.get(db, request.id)
    assert refreshed is not None and refreshed.status == STATUS_ACCEPTED
    assert bot.send_message.call_args[0][0] == 5001
    assert "qabul qilindi" in bot.send_message.call_args[0][1]
    assert "Qabul qilindi" in callback.message.edit_text.call_args[0][0]


# --- F5.5 admin API -------------------------------------------------------------


@pytest.mark.asyncio
async def test_admin_api_list_update_and_stats(db: AsyncSession) -> None:
    from app.api.v1 import lawyer_requests as api

    user = await _db_user(db)
    first = await LawyerRequestService.create(db, user.id, "Jizzax", "Birinchi", "📅 Ertaga")
    await LawyerRequestService.create(db, user.id, "Xorazm", "Ikkinchi", "📞 Hozir")

    listed = await api.list_requests(db, request_status="new")
    assert [r["summary"] for r in listed] == ["Ikkinchi", "Birinchi"]
    assert listed[0]["client_phone"] == "+998901112233"

    with patch(
        "app.bot.handlers.public.lawyer_request.notify_client_status", AsyncMock(return_value=True)
    ) as notify:
        updated = await api.update_request(
            first.id, api.RequestUpdate(status="accepted", lawyer_note=" Ertaga qo'ng'iroq "), db
        )
    assert updated["status"] == "accepted"
    assert updated["lawyer_note"] == "Ertaga qo'ng'iroq"
    assert updated["client_notified"] is True
    assert updated["responded_at"] is not None
    notify.assert_awaited_once()

    stats = await api.request_stats(db)
    assert stats["counts"]["new"] == 1 and stats["counts"]["accepted"] == 1
    assert stats["avg_response_minutes"] is not None


@pytest.mark.asyncio
async def test_admin_api_note_only_does_not_notify(db: AsyncSession) -> None:
    from fastapi import HTTPException

    from app.api.v1 import lawyer_requests as api

    user = await _db_user(db)
    request = await LawyerRequestService.create(db, user.id, "Navoiy", "Ish", "📞 Hozir")
    with patch(
        "app.bot.handlers.public.lawyer_request.notify_client_status", AsyncMock()
    ) as notify:
        updated = await api.update_request(request.id, api.RequestUpdate(lawyer_note="izoh"), db)
    notify.assert_not_awaited()
    assert updated["status"] == "new" and updated["responded_at"] is None
    with pytest.raises(HTTPException):
        await api.update_request(9999, api.RequestUpdate(status="closed"), db)


# --- F6 tools -----------------------------------------------------------------


def test_build_prompt_truncates_materials() -> None:
    prompt = build_prompt("§" * (MAX_MATERIAL_CHARS + 500), legal_context="JK 1-modda")
    assert prompt.count("§") == MAX_MATERIAL_CHARS
    assert "<legal_context>" in prompt


@pytest.mark.asyncio
async def test_tools_case_mode_single_call() -> None:
    llm = MagicMock()
    llm.generate_plain = AsyncMock(return_value=" 1) Fabula ")
    result = await LawyerToolsService(llm=llm).run(MODE_CASE, "materiallar", "uz")
    assert result.analysis == "1) Fabula" and result.document is None
    system = llm.generate_plain.call_args.kwargs["system_instruction"]
    assert "Fabula" in system and "o'ylab topmang" in system


@pytest.mark.asyncio
async def test_tools_counter_mode_returns_objection() -> None:
    llm = MagicMock()
    llm.generate_plain = AsyncMock(
        side_effect=["1. Zaif joy", '{"title": "E\'tiroz", "body": "Matn [_____]"}']
    )
    result = await LawyerToolsService(llm=llm).run(MODE_COUNTER, "da'vo", "uz")
    assert result.document is not None
    assert result.document.title == "E'tiroz"
    assert "<weaknesses>" in llm.generate_plain.call_args.kwargs["prompt"]


@pytest.mark.asyncio
async def test_tools_unknown_mode() -> None:
    with pytest.raises(ValueError):
        await LawyerToolsService(llm=MagicMock()).run("nope", "x", "uz")


@pytest.mark.asyncio
async def test_tool_entry_ignored_for_clients() -> None:
    from app.bot.handlers.public import lawyer_tools

    message = MagicMock()
    message.from_user.id = 10
    message.answer = AsyncMock()
    command = MagicMock(command="tahlil")
    state = _state()
    with patch.object(lawyer_tools, "is_staff", AsyncMock(return_value=False)):
        await lawyer_tools.handle_tool_entry(message, command, state, AsyncMock())
    assert await state.get_state() is None
    message.answer.assert_not_called()


@pytest.mark.asyncio
async def test_tool_collect_and_run_for_lawyer() -> None:
    from app.bot.handlers.public import lawyer_tools

    state = _state()
    with patch.object(lawyer_tools, "is_staff", AsyncMock(return_value=True)):
        entry = MagicMock()
        entry.from_user.id = 77
        entry.answer = AsyncMock()
        await lawyer_tools.handle_tool_entry(entry, MagicMock(command="majlis"), state, AsyncMock())
        assert await state.get_state() == LawyerToolStates.collecting.state

        material = MagicMock()
        material.document = None
        material.voice = None
        material.text = "Da'vogar 10 mln so'm talab qilmoqda"
        material.answer = AsyncMock()
        await lawyer_tools.handle_tool_material(material, state, MagicMock(), user=_client())
        assert "1 ta material" in material.answer.call_args[0][0]

        service = MagicMock()
        service.run = AsyncMock(return_value=MagicMock(analysis="Tezislar", document=None))
        callback = MagicMock()
        callback.from_user.id = 77
        callback.answer = AsyncMock()
        callback.message = MagicMock(spec=Message)
        callback.message.chat = MagicMock(id=77)
        callback.message.answer = AsyncMock()
        callback.message.edit_reply_markup = AsyncMock()
        bot = MagicMock()
        bot.send_chat_action = AsyncMock()
        with (
            patch.object(lawyer_tools, "get_tools_service", return_value=service),
            patch.object(lawyer_tools, "legal_context", AsyncMock(return_value="")),
        ):
            await lawyer_tools.handle_tool_run(callback, state, AsyncMock(), bot, user=_client())

    assert await state.get_state() is None
    assert service.run.call_args[0][0] == "hearing"
    assert "Da'vogar" in service.run.call_args[0][1]
    assert "Tezislar" in callback.message.answer.call_args[0][0]

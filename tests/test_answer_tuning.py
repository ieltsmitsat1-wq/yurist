"""/sozlash: lawyer corrections are saved and injected into every AI answer."""

from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.services import answer_guideline_service as guidelines
from app.services.ai.llm_client import LLMService

_RAW = 'Javob.\n```json\n{"is_legal_case": true, "risk_level": "low", "risk_score": 10, "cta_type": "none"}\n```'


@pytest_asyncio.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as s:
        yield s
    await engine.dispose()


@pytest.mark.asyncio
async def test_add_list_and_deactivate(session: AsyncSession) -> None:
    first = await guidelines.add_guideline(session, "Avval hujjatlarini so'ra", question="Qarz", bot_answer="X")
    second = await guidelines.add_guideline(session, "Moddani aytma")

    active = await guidelines.list_active(session)
    assert [g.id for g in active] == [second.id, first.id]  # newest first

    assert await guidelines.deactivate_guideline(session, first.id) is True
    assert await guidelines.deactivate_guideline(session, first.id) is False
    assert [g.id for g in await guidelines.list_active(session)] == [second.id]


@pytest.mark.asyncio
async def test_prompt_block_contains_instruction_and_context(session: AsyncSession) -> None:
    g = await guidelines.add_guideline(
        session, "Bunday savolda avval tilxat bormi deb so'ra", question="Qarzni qanday undiraman?", bot_answer="Sudga boring."
    )
    block = guidelines.build_guidelines_block([g])
    assert block is not None
    assert "Bunday savolda avval tilxat bormi deb so'ra" in block
    assert "Qarzni qanday undiraman?" in block
    assert "Sudga boring." in block
    assert guidelines.build_guidelines_block([]) is None


@pytest.mark.asyncio
async def test_guidelines_reach_system_prompt() -> None:
    llm = LLMService.__new__(LLMService)
    llm._generate_text = AsyncMock(return_value=_RAW)  # type: ignore[method-assign]

    await llm.analyze_legal_inquiry("Qarz", language="uz", lawyer_guidelines="1. Yurist ko'rsatmasi: Moddani aytma")
    system = llm._generate_text.call_args.kwargs["system_instruction"]
    assert "YURISTNING KO'RSATMALARI" in system
    assert "Moddani aytma" in system
    # Corrections come last so they override the generic style rule.
    assert system.rstrip().endswith("Moddani aytma")


@pytest.mark.asyncio
async def test_no_guidelines_no_block() -> None:
    llm = LLMService.__new__(LLMService)
    llm._generate_text = AsyncMock(return_value=_RAW)  # type: ignore[method-assign]

    await llm.analyze_legal_inquiry("Qarz", language="ru", lawyer_guidelines="")
    system = llm._generate_text.call_args.kwargs["system_instruction"]
    assert "УКАЗАНИЯ ЮРИСТА" not in system


@pytest.mark.asyncio
async def test_saved_guideline_is_used_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(guidelines, "get_prompt_block", AsyncMock(return_value="1. Yurist ko'rsatmasi: Qisqa yoz"))
    llm = LLMService.__new__(LLMService)
    llm._generate_text = AsyncMock(return_value=_RAW)  # type: ignore[method-assign]

    await llm.analyze_legal_inquiry("Qarz", language="uz")
    assert "Qisqa yoz" in llm._generate_text.call_args.kwargs["system_instruction"]


@pytest.mark.asyncio
async def test_sozlash_is_ignored_for_clients(monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import MagicMock

    from app.bot.handlers.public import answer_tuning

    monkeypatch.setattr(answer_tuning, "is_staff", AsyncMock(return_value=False))
    message = MagicMock()
    message.answer = AsyncMock()
    state = MagicMock()
    state.set_state = AsyncMock()

    await answer_tuning.handle_tuning_entry(message, state, MagicMock())
    message.answer.assert_not_awaited()
    state.set_state.assert_not_awaited()


@pytest.mark.asyncio
async def test_instruction_is_saved_and_answer_regenerated(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import MagicMock

    from app.bot.handlers.public import answer_tuning
    from app.bot.states import AnswerTuningStates

    generate = AsyncMock(return_value=("Yangi javob", "phone_consultation"))
    monkeypatch.setattr(answer_tuning, "_generate", generate)

    waiting = MagicMock()
    waiting.edit_text = AsyncMock()
    message = MagicMock()
    message.text = "Avval tilxat bormi deb so'ra"
    message.from_user.id = 42
    message.from_user.full_name = "Yurist"
    message.answer = AsyncMock(return_value=waiting)

    state = MagicMock()
    state.get_data = AsyncMock(return_value={"question": "Qarz qaytmayapti", "answer": "Sudga boring"})
    state.set_state = AsyncMock()
    state.update_data = AsyncMock()

    await answer_tuning.handle_instruction(message, state, session, user=None)

    saved = await guidelines.list_active(session)
    assert len(saved) == 1
    assert saved[0].instruction == "Avval tilxat bormi deb so'ra"
    assert saved[0].question == "Qarz qaytmayapti"
    assert saved[0].bot_answer == "Sudga boring"
    assert saved[0].created_by_telegram_id == 42

    generate.assert_awaited_once()
    assert generate.call_args.args[1] == "Qarz qaytmayapti"
    state.set_state.assert_awaited_with(AnswerTuningStates.reviewing)
    shown = waiting.edit_text.call_args.args[0]
    assert "Yangi javob" in shown
    assert "Telefon orqali konsultatsiya" in shown


def _fake_message() -> tuple[object, object]:
    from unittest.mock import MagicMock

    waiting = MagicMock()
    waiting.edit_text = AsyncMock()
    message = MagicMock()
    message.answer = AsyncMock(return_value=waiting)
    return message, waiting


def _fake_state(data: dict[str, object], current: str | None = None) -> object:
    from unittest.mock import MagicMock

    state = MagicMock()
    state.get_data = AsyncMock(return_value=data)
    state.get_state = AsyncMock(return_value=current)
    state.set_state = AsyncMock()
    state.update_data = AsyncMock()
    return state


@pytest.mark.asyncio
async def test_failed_regeneration_leaves_instruction_mode(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.bot.handlers.public import answer_tuning
    from app.bot.states import AnswerTuningStates

    monkeypatch.setattr(answer_tuning, "_generate", AsyncMock(side_effect=RuntimeError("timeout")))
    message, _ = _fake_message()
    message.text = "Moddani aytma"  # type: ignore[attr-defined]
    message.from_user.id = 1  # type: ignore[attr-defined]
    message.from_user.full_name = "Yurist"  # type: ignore[attr-defined]
    state = _fake_state({"question": "Qarz", "answer": "X"})

    await answer_tuning.handle_instruction(message, state, session, user=None)  # type: ignore[arg-type]

    # The next message must be treated as a test question, not saved as a correction.
    state.set_state.assert_awaited_with(AnswerTuningStates.waiting_question)  # type: ignore[attr-defined]
    assert len(await guidelines.list_active(session)) == 1


@pytest.mark.asyncio
async def test_text_after_answer_asks_whether_it_is_a_correction() -> None:
    from app.bot.handlers.public import answer_tuning

    message, _ = _fake_message()
    message.text = "qisqaroq yoz"  # type: ignore[attr-defined]
    state = _fake_state({})

    await answer_tuning.handle_text_after_answer(message, state)  # type: ignore[arg-type]

    state.update_data.assert_awaited_with(pending_text="qisqaroq yoz")  # type: ignore[attr-defined]
    kb = message.answer.call_args.kwargs["reply_markup"]  # type: ignore[attr-defined]
    callbacks = {b.callback_data for row in kb.inline_keyboard for b in row}
    assert callbacks == {"sozlash:as_fix", "sozlash:as_question"}


@pytest.mark.asyncio
async def test_pending_text_saved_as_correction(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import MagicMock

    from aiogram.types import Message

    from app.bot.handlers.public import answer_tuning
    from app.bot.states import AnswerTuningStates

    monkeypatch.setattr(answer_tuning, "is_staff", AsyncMock(return_value=True))
    monkeypatch.setattr(answer_tuning, "_generate", AsyncMock(return_value=("Yangi", "phone_consultation")))
    bot_message = MagicMock(spec=Message)
    waiting = MagicMock()
    waiting.edit_text = AsyncMock()
    bot_message.answer = AsyncMock(return_value=waiting)
    callback = MagicMock()
    callback.data = "sozlash:as_fix"
    callback.message = bot_message
    callback.from_user.id = 7
    callback.from_user.full_name = "Yurist"
    callback.answer = AsyncMock()
    state = _fake_state(
        {"question": "Qarz", "answer": "Eski", "pending_text": "qisqaroq yoz"},
        current=AnswerTuningStates.reviewing.state,
    )

    await answer_tuning.handle_pending_choice(callback, state, session, user=None)  # type: ignore[arg-type]

    saved = await guidelines.list_active(session)
    assert [g.instruction for g in saved] == ["qisqaroq yoz"]
    assert saved[0].created_by_telegram_id == 7


def test_long_answer_preview_fits_telegram_limit() -> None:
    from app.bot.handlers.public import answer_tuning

    text = answer_tuning._format_review("a" * 10_000, "phone_consultation")
    assert len(text) < 4096


@pytest.mark.asyncio
async def test_guidelines_prompt_states_newest_wins() -> None:
    llm = LLMService.__new__(LLMService)
    llm._generate_text = AsyncMock(return_value=_RAW)  # type: ignore[method-assign]

    await llm.analyze_legal_inquiry("Qarz", language="uz", lawyer_guidelines="1. X\n2. Y")
    assert "yangisini" in llm._generate_text.call_args.kwargs["system_instruction"]


@pytest.mark.asyncio
async def test_cache_refreshes_after_change(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    class _Ctx:
        async def __aenter__(self) -> object:
            calls["n"] += 1
            return object()

        async def __aexit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr("app.db.session.AsyncSessionLocal", lambda: _Ctx())
    monkeypatch.setattr(guidelines, "list_active", AsyncMock(return_value=[]))
    guidelines.invalidate_cache()

    await guidelines.get_prompt_block()
    await guidelines.get_prompt_block()
    assert calls["n"] == 1  # cached

    guidelines.invalidate_cache()
    await guidelines.get_prompt_block()
    assert calls["n"] == 2

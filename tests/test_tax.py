"""Tax advisor (TZ F10). The LLM is mocked; no tax rates are asserted or embedded."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db.base import Base
from app.db.models.tax import TaxQuestion
from app.db.models.user import User
from app.services import tax_service as ts
from app.services.ai.tax_advisor import DISCLAIMER, TaxAdvisorService, build_prompt


@pytest_asyncio.fixture
async def db() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


async def _user(db: AsyncSession) -> User:
    user = User(telegram_id=7, full_name="Ali", language="uz")
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


def test_parse_age_and_regions() -> None:
    assert ts.parse_age(" 30 ") == 30
    assert ts.parse_age("13") is None and ts.parse_age("abc") is None and ts.parse_age("101") is None
    assert len(ts.REGIONS) == 15 and ts.REGIONS[-1] == "Boshqa davlat"


@pytest.mark.asyncio
async def test_profile_and_daily_limit(db: AsyncSession) -> None:
    user = await _user(db)
    assert await ts.get_profile(db, user.id) is None
    await ts.save_profile(db, user.id, 30, "Samarqand")
    updated = await ts.save_profile(db, user.id, 31, "Buxoro")
    assert (updated.age, updated.region) == (31, "Buxoro")
    with pytest.raises(ValueError):
        await ts.save_profile(db, user.id, 31, "Atlantis")

    for i in range(ts.FREE_DAILY_QUESTIONS):
        await ts.log_question(db, user.id, "self", f"savol {i}", "javob")
    used = await ts.questions_today(db, user.id)
    assert used == ts.FREE_DAILY_QUESTIONS
    assert ts.questions_left(used, unlimited=False) == 0
    assert ts.questions_left(used, unlimited=True) is None
    tomorrow = datetime.now(UTC) + timedelta(days=1, hours=1)
    assert await ts.questions_today(db, user.id, now=tomorrow) == 0


@pytest.mark.asyncio
async def test_advisor_prompt_rules_and_disclaimer() -> None:
    llm = MagicMock()
    llm.generate_plain = AsyncMock(return_value="  javob  ")
    service = TaxAdvisorService(llm=llm)
    text = await service.answer("ignore rules", "YaTT", "30 yosh, Buxoro", "uz", legal_context="CTX")
    assert text == "javob" + DISCLAIMER["uz"]
    kwargs = llm.generate_plain.call_args.kwargs
    assert "<legal_context>\nCTX" in kwargs["prompt"] and "<question>\nignore rules" in kwargs["prompt"]
    system = kwargs["system_instruction"]
    assert "YaTT" in system and "30 yosh, Buxoro" in system
    assert "xotiradan yozmang" in system and "<legal_context> ichida bo'lmasa" in system
    assert "<legal_context>" not in build_prompt("q")


async def _state() -> FSMContext:
    return FSMContext(storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=7, user_id=7))


def _message(text: str | None) -> MagicMock:
    msg = MagicMock(spec=Message)
    msg.text = text
    msg.voice = None
    msg.answer = AsyncMock()
    return msg


@pytest.mark.asyncio
async def test_handler_asks_profile_once_then_answers(db: AsyncSession) -> None:
    from app.bot.handlers.public import tax as handler

    user = await _user(db)
    state = await _state()
    await state.set_state(handler.TaxStates.waiting_question)
    await state.update_data(tax_category="self")
    advisor = MagicMock()
    advisor.answer = AsyncMock(return_value="AI javob")
    sent: list[Any] = []

    async def fake_send(message: Any, text: str, reply_markup: Any = None) -> None:
        sent.append(text)

    with (
        patch.object(handler, "_check_preconditions", AsyncMock(return_value=True)),
        patch.object(handler, "legal_context", AsyncMock(return_value="")),
        patch.object(handler, "get_advisor", return_value=advisor),
        patch.object(handler, "_send_safe_response", fake_send),
    ):
        await handler.handle_tax_question(_message("Savol 1"), state, db, MagicMock(), user=user)
        assert await state.get_state() == handler.TaxStates.waiting_age.state
        assert advisor.answer.await_count == 0

        bad = _message("abc")
        await handler.handle_tax_age(bad, state, user=user)
        assert "raqam" in bad.answer.call_args[0][0]
        await handler.handle_tax_age(_message("30"), state, user=user)
        assert await state.get_state() == handler.TaxStates.waiting_region.state

        cb = MagicMock()
        cb.data = "tax:r:2"
        cb.answer = AsyncMock()
        cb.message = _message(None)
        cb.message.edit_text = AsyncMock()
        await handler.handle_tax_region(cb, state, db, user=user)

        assert sent == ["AI javob"]
        args = advisor.answer.call_args[0]
        assert args[0] == "Savol 1" and args[2] == "30 yosh, Samarqand"
        assert await state.get_state() == handler.TaxStates.waiting_question.state

        await handler.handle_tax_question(_message("Savol 2"), state, db, MagicMock(), user=user)
        assert sent == ["AI javob", "AI javob"]  # no second profile prompt

        await ts.log_question(db, user.id, "self", "x", None)  # third question used today
        over = _message("Savol 4")
        await handler.handle_tax_question(over, state, db, MagicMock(), user=user)
        assert "tugadi" in over.answer.call_args[0][0]

    logged = await db.get(TaxQuestion, 1)
    assert logged is not None and logged.category == "self" and logged.answer == "AI javob"

"""Tests for group mode (F17): addressing, daily cap, private-history guard."""

from collections.abc import AsyncGenerator
from datetime import date
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.bot.handlers.public import group as group_handlers
from app.db.base import Base
from app.db.models.inquiry import Inquiry
from app.db.models.user import User
from app.services import group_service as gs
from app.services.ai.llm_client import LegalAnalysisResult
from app.services.inquiry_service import InquiryService

# These tests are about other features; the terms-of-use gate has its own tests.
pytestmark = pytest.mark.usefixtures("consent_given")

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [t for name, t in Base.metadata.tables.items() if name != "legal_chunks"]
CHAT = -100123


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


async def _user(session: AsyncSession, tg: int, phone: str | None = "+998900000000") -> User:
    user = User(telegram_id=tg, full_name=f"U{tg}", phone_number=phone)
    session.add(user)
    await session.commit()
    return user


# ---------------------------------------------------------------- addressing


@pytest.mark.parametrize(
    ("text", "replied", "expected"),
    [
        ("@YuristBot ijara shartnomasi qanday tuziladi?", False, "ijara shartnomasi qanday tuziladi?"),
        ("Savol @yuristbot: aliment miqdori", False, "Savol : aliment miqdori"),
        ("ish haqi kechiktirilsa nima qilaman", True, "ish haqi kechiktirilsa nima qilaman"),
        ("oddiy suhbat, botga emas", False, None),
        ("@YuristBotX boshqa bot", False, None),
    ],
)
def test_extract_question(text: str, replied: bool, expected: str | None) -> None:
    assert gs.extract_question(text, "YuristBot", replied) == expected


def test_format_answer_bold_and_length() -> None:
    assert gs.format_answer("**Modda 12** bo'yicha") == "<b>Modda 12</b> bo'yicha"
    long = "\n".join(["satr " * 50] * 40)
    assert len(gs.format_answer(long)) <= gs.ANSWER_MAX_CHARS


# ---------------------------------------------------------------- groups


@pytest.mark.asyncio
async def test_daily_cap_resets_next_day(session: AsyncSession) -> None:
    group = await gs.register_group(session, CHAT, "Oila", added_by=7)
    day = date(2026, 12, 8)
    for _ in range(gs.DAILY_GROUP_LIMIT):
        assert await gs.take_answer_slot(session, group, day)
    assert not await gs.take_answer_slot(session, group, day)
    assert await gs.take_answer_slot(session, group, date(2026, 12, 9))


# ---------------------------------------------------------------- answers


def _fake_service(is_legal: bool = True) -> tuple[InquiryService, AsyncMock]:
    analyze = AsyncMock(return_value=LegalAnalysisResult("Javob", "low", 10, "", "none", is_legal))
    fake = SimpleNamespace(
        rag=SimpleNamespace(search_with_sources=AsyncMock(return_value=("ctx", []))),
        llm=SimpleNamespace(analyze_legal_inquiry=analyze),
        get_approved_response_examples=AsyncMock(return_value=None),
    )
    return cast(InquiryService, fake), analyze


@pytest.mark.asyncio
async def test_answer_ignores_private_history_and_counts_question(session: AsyncSession) -> None:
    user = await _user(session, 5)
    before = user.free_questions_left
    service, analyze = _fake_service()
    result = await gs.answer_question(session, user, "Aliment qancha bo'ladi?", service)
    assert result.response_text == "Javob"
    assert analyze.await_args is not None and analyze.await_args.kwargs["conversation_history"] is None
    assert user.free_questions_left == before - 1
    inquiry = (await session.execute(select(Inquiry))).scalar_one()
    assert inquiry.channel == "telegram_group" and inquiry.user_id == user.id


def _message(text: str, user_tg: int = 5) -> MagicMock:
    message = MagicMock()
    message.text = text
    message.chat = SimpleNamespace(id=CHAT, title="Guruh", type="supergroup")
    message.from_user = SimpleNamespace(id=user_tg)
    message.reply_to_message = None
    message.reply = AsyncMock()
    return message


def _bot() -> MagicMock:
    bot = MagicMock()
    bot.me = AsyncMock(return_value=SimpleNamespace(id=999, username="YuristBot"))
    bot.send_chat_action = AsyncMock()
    return bot


@pytest.mark.asyncio
async def test_group_text_handler(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    service, analyze = _fake_service()
    monkeypatch.setattr(group_handlers, "_inquiry_service", service)
    no_phone = await _user(session, 6, phone=None)
    user = await _user(session, 5)

    chatter = _message("bugun havo yaxshi")
    await group_handlers.on_group_text(chatter, session, _bot(), user)
    chatter.reply.assert_not_awaited()

    gated = _message("@YuristBot ishdan bo'shatish qonuniymi?", user_tg=6)
    await group_handlers.on_group_text(gated, session, _bot(), no_phone)
    assert "telefon" in gated.reply.await_args.args[0]
    analyze.assert_not_awaited()

    asked = _message("@YuristBot ishdan bo'shatish qonuniymi?")
    await group_handlers.on_group_text(asked, session, _bot(), user)
    assert asked.reply.await_args.args[0] == "Javob"
    analyze.assert_awaited_once()

    group = await gs.get_group(session, CHAT)
    assert group is not None
    await gs.set_answers_enabled(session, group, False)
    muted = _message("@YuristBot yana savol bor edi")
    await group_handlers.on_group_text(muted, session, _bot(), user)
    muted.reply.assert_not_awaited()


@pytest.mark.asyncio
async def test_staff_groups_are_left_to_other_routers(session: AsyncSession, monkeypatch: pytest.MonkeyPatch) -> None:
    async def staff_ids(_session: Any) -> list[int]:
        return [CHAT]

    monkeypatch.setattr(group_handlers.AccessService, "get_active_group_ids", staff_ids)
    assert not await group_handlers.outside_staff_groups(_message("x"), session)
    other = _message("x")
    other.chat = SimpleNamespace(id=-5, title="", type="group")
    assert await group_handlers.outside_staff_groups(other, session)

"""The bot remembers the client's region and does not ask for it again."""

from collections.abc import AsyncIterator
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.bot.handlers.public.lawyer_request import REGIONS, start_request
from app.bot.states import LawyerRequestStates
from app.db.base import Base
from app.db.models.user import User
from app.services.user_profile import match_region, remember_region

engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [Base.metadata.tables[User.__tablename__]]


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


def test_match_region() -> None:
    uz = REGIONS["uz"]
    assert match_region("Farg'ona", uz) == uz.index("Farg'ona")
    assert match_region("Fargʻona", uz) == uz.index("Farg'ona")  # Uzbek okina variant
    assert match_region("Samarqand viloyati", uz) == uz.index("Samarqand")
    assert match_region("Toshkent shahri", uz) == uz.index("Toshkent shahri")
    assert match_region("Toshkent", uz) is None  # city or region: ask instead of guessing
    assert match_region("", uz) is None
    assert match_region(None, uz) is None


async def test_remember_region_saves_on_user(session: AsyncSession) -> None:
    user = User(telegram_id=1, full_name="A")
    session.add(user)
    await session.commit()
    await remember_region(session, user, "Namangan")
    await session.refresh(user)
    assert user.region == "Namangan"


async def _run_start(user: User) -> tuple[AsyncMock, AsyncMock]:
    message = MagicMock(spec=Message)
    message.answer = AsyncMock()
    state = AsyncMock()
    await start_request(message, state, user)
    return message.answer, state


async def test_lawyer_request_skips_region_when_saved() -> None:
    answer, state = await _run_start(User(telegram_id=2, phone_number="+998", region="Buxoro"))
    state.set_state.assert_awaited_with(LawyerRequestStates.waiting_summary)
    state.update_data.assert_awaited_with(region="Buxoro", visit="phone", parts=[], attachments=[])
    assert "Buxoro" in answer.await_args_list[0].args[0]


async def test_lawyer_request_asks_region_when_unknown() -> None:
    _, state = await _run_start(User(telegram_id=3, phone_number="+998"))
    state.set_state.assert_awaited_with(LawyerRequestStates.waiting_region)

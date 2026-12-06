"""Tests for automatic CRM updates (phone shared, payment confirmed, SOS)."""

from collections.abc import AsyncGenerator

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from app.db.base import Base
from app.db.models.crm import CrmLeadProfile, CrmNote, CrmTask
from app.db.models.user import User
from app.services import lead_automation

engine = create_async_engine(
    "sqlite+aiosqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
TABLES = [t for name, t in Base.metadata.tables.items() if name != "legal_chunks"]


@pytest.fixture
async def session() -> AsyncGenerator[AsyncSession, None]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=TABLES)
    async with SessionLocal() as s:
        yield s
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all, tables=TABLES)


async def _user(session: AsyncSession, status: str = "new") -> User:
    user = User(telegram_id=777001, full_name="Ali", lead_status=status)
    session.add(user)
    await session.commit()
    return user


async def _open_tasks(session: AsyncSession, user_id: int) -> list[CrmTask]:
    res = await session.execute(
        select(CrmTask).where(CrmTask.user_id == user_id, CrmTask.status == "open")
    )
    return list(res.scalars().all())


@pytest.mark.asyncio
async def test_phone_marks_verified_and_creates_single_call_task(session: AsyncSession) -> None:
    user = await _user(session)
    await lead_automation.on_phone_captured(session, user)
    await lead_automation.on_phone_captured(session, user)  # repeated: no duplicate task
    await session.commit()

    assert user.lead_status == "verified_lead"
    tasks = await _open_tasks(session, user.id)
    assert [t.title for t in tasks] == [lead_automation.CALL_TASK_TITLE]


@pytest.mark.asyncio
async def test_phone_does_not_move_advanced_lead_back(session: AsyncSession) -> None:
    user = await _user(session, "proposal_sent")
    await lead_automation.on_phone_captured(session, user)
    await session.commit()
    assert user.lead_status == "proposal_sent"


@pytest.mark.asyncio
async def test_payment_wins_deal_and_logs_note(session: AsyncSession) -> None:
    user = await _user(session, "verified_lead")
    await lead_automation.on_payment_confirmed(session, user.id, 150000)
    await session.commit()

    await session.refresh(user)
    assert user.lead_status == "closed_won"
    notes = (await session.execute(select(CrmNote.text).where(CrmNote.user_id == user.id))).scalars().all()
    assert any("150000" in n for n in notes)


@pytest.mark.asyncio
async def test_sos_sets_high_priority_and_urgent_task(session: AsyncSession) -> None:
    user = await _user(session)
    await lead_automation.on_sos(session, user, "Meni hibsga olishmoqchi")
    await session.commit()

    profile = (
        await session.execute(select(CrmLeadProfile).where(CrmLeadProfile.user_id == user.id))
    ).scalar_one()
    assert profile.priority == "high"
    tasks = await _open_tasks(session, user.id)
    assert tasks[0].title == lead_automation.SOS_TASK_TITLE
    assert tasks[0].description == "Meni hibsga olishmoqchi"


@pytest.mark.asyncio
async def test_failed_crm_extras_do_not_block_stage_promotion(
    session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = await _user(session)

    async def boom(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("task table broken")

    monkeypatch.setattr(lead_automation, "_ensure_open_task", boom)
    await lead_automation.on_phone_captured(session, user)
    await session.commit()

    # Core promotion survives a CRM failure; only the note/task are lost
    assert user.lead_status == "verified_lead"
    notes = (await session.execute(select(CrmNote).where(CrmNote.user_id == user.id))).scalars().all()
    assert notes == []
